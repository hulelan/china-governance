"""
Ministry of Commerce (商务部 / MOFCOM) crawler.

Two data sources:
  1. Main site (www.mofcom.gov.cn/zwgk/zcfb/) — 2,200+ policy releases
     Uses an API that returns rendered HTML: /api-gateway/jpaas-publish-server/front/page/build/unit
     Article detail pages have meta tags (ArticleTitle, PubDate, ContentSource, Keywords)
     and body in <div class="art-con"> or <div ergodic="article" class="art-con">.

  2. Export control subdomain (exportcontrol.mofcom.gov.cn) — dedicated portal
     JSON API: /edi_ecms_web_front/front/column/getColumnList (paginated news)
     JSON API: /edi_ecms_web_front/front/column/getColumnListZcfgGn (domestic policy catalog)
     Article detail pages have inline HTML body in <div class="bd"> after JS variables.

Sections:
  Main site:
    zcfb      — 政策发布 (policy releases, ~2,300 docs)

  Export control subdomain:
    ec_gndt   — 国内动态 (domestic export control news, columnID=1, ~320 docs)
    ec_gjdt   — 国际动态 (international export control news, columnID=2, ~230 docs)
    ec_zcfg   — 政策法规 (export control laws/regulations, domestic catalog)
    ec_gfgd   — 各方观点 (expert perspectives, columnID=16, ~80 docs)
    ec_cjwt   — 常见问题 (FAQ, columnID=17, ~25 docs)

Usage:
    python -m crawlers.mofcom                        # Crawl all sections
    python -m crawlers.mofcom --section ec_gndt      # Export control domestic news only
    python -m crawlers.mofcom --section zcfb         # Main site policy releases only
    python -m crawlers.mofcom --stats                # Show database stats
    python -m crawlers.mofcom --list-only            # List URLs without fetching bodies
    python -m crawlers.mofcom --db documents_new.db  # Write to separate DB
"""

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

from crawlers.press_text import div_text, html_to_text
from crawlers.base import (
    REQUEST_DELAY,
    fetch,
    init_db,
    log,
    next_id,
    save_raw_html,
    show_stats,
    store_document,
    store_site,
    USER_AGENT,
)

SITE_KEY = "mofcom"
SITE_CFG = {
    "name": "Ministry of Commerce",
    "base_url": "https://www.mofcom.gov.cn",
    "admin_level": "central",
}

CST = timezone(timedelta(hours=8))

EC_BASE = "http://exportcontrol.mofcom.gov.cn"

# --- Sections ---

SECTIONS = {
    # Main site
    "zcfb": {
        "name": "政策发布",
        "source": "main",
        "referer": "/zwgk/zcfb/",
    },
    # Press columns of the main site (added 2026-11-25). Same jpaas listing API as
    # zcfb — same webId / tplSetId / tagId — and only the pageId differs; it is the
    # <meta name="ColId"> of each column's index.html.
    "xwfyrth": {
        "name": "新闻发言人谈话",
        "source": "main",
        "page_id": "625b494d0adc47c885f5e1a18ee42b94",
        "referer": "/xwfb/xwfyrth/index.html",
    },
    "xwfbh": {
        "name": "新闻发布会",
        "source": "press",      # rows are conference mini-sites, not articles: see crawl_press_section
        "page_id": "8b2070bd42444e2db135724c912e13d8",
        "referer": "/xwfbh/index.html",
    },
    "ldrhd": {
        "name": "领导人活动",
        "source": "main",
        "page_id": "ee2cfa3f1f534d108378ece1327ee791",
        "referer": "/xwfb/ldrhd/index.html",
    },
    # Export control subdomain — paginated news via getColumnList API
    "ec_gndt": {
        "name": "出口管制-国内动态",
        "source": "ec_list",
        "column_id": 1,
    },
    "ec_gjdt": {
        "name": "出口管制-国际动态",
        "source": "ec_list",
        "column_id": 2,
    },
    "ec_gfgd": {
        "name": "出口管制-各方观点",
        "source": "ec_list",
        "column_id": 16,
    },
    "ec_cjwt": {
        "name": "出口管制-常见问题",
        "source": "ec_list",
        "column_id": 17,
    },
    # Export control — policy/regulation catalog (single API call, not paginated)
    "ec_zcfg": {
        "name": "出口管制-政策法规",
        "source": "ec_zcfg",
    },
}


def _parse_date(date_str: str) -> int:
    """Convert date string to Unix timestamp at midnight CST."""
    date_str = (
        date_str.replace("/", "-")
        .replace("年", "-")
        .replace("月", "-")
        .replace("日", "")
        .strip()
    )
    try:
        dt = datetime.strptime(date_str[:10], "%Y-%m-%d").replace(tzinfo=CST)
        return int(dt.timestamp())
    except ValueError:
        return 0


def _extract_doc_number(title: str) -> str:
    """Extract 文号 from title if present (e.g., 商务部公告2026年第11号)."""
    # Pattern: 商务部公告YYYY年第N号
    m = re.search(r"(商务部(?:公告|令)\d{4}年第\d+号)", title)
    if m:
        return m.group(1)
    # Standard bracket pattern
    m = re.search(r"[（(]([^）)]*[〕\]][^）)]*号)[）)]", title)
    if m:
        return m.group(1)
    return ""


# ====================================================================
# Main site (www.mofcom.gov.cn) — API-based listing + HTML detail pages
# ====================================================================

MAIN_API_URL = (
    "https://www.mofcom.gov.cn/api-gateway/jpaas-publish-server"
    "/front/page/build/unit"
)
MAIN_API_PARAMS = {
    "parseType": "bulidstatic",
    "webId": "8f43c7ad3afc411fb56f281724b73708",
    "tplSetId": "52551ea0e2c14bca8c84792f7aa37ead",
    "pageType": "column",
    "tagId": "分页列表",
    "editType": "null",
    "pageId": "fc8bdff48fa345a48b651c1285b70b8f",
}
MAIN_ROWS_PER_PAGE = 15
MAIN_BASE = "https://www.mofcom.gov.cn"


def _parse_main_listing(html: str) -> tuple[list[dict], int]:
    """Listing-API HTML fragment -> (items, total). Pure; pinned by tests."""
    items = []
    for m in re.finditer(
        r'<a\s+href="([^"]+)"[^>]*title="([^"]+)"[^>]*>.*?</a>\s*<span>\[(\d{4}-\d{2}-\d{2})\]</span>',
        html,
        re.DOTALL,
    ):
        href, title, date_str = m.group(1), m.group(2), m.group(3)
        doc_url = href if href.startswith("http") else MAIN_BASE + href
        # the CMS hard-wraps title="" attributes; a line break is layout, not content
        title = re.sub(r"\s*[\r\n]+\s*", "", title).strip()
        items.append({"url": doc_url, "title": title, "date_str": date_str})
    total = 0
    count_m = re.search(r'count="(\d+)"', html)
    if count_m:
        total = int(count_m.group(1))
    return items, total


def _fetch_main_listing(page_no: int, page_id: str = "",
                        referer: str = "/zwgk/zcfb/", parser=None) -> tuple[list[dict], int]:
    """Fetch one page from the main MOFCOM policy listing API.

    Returns (items, total_count).
    Each item: {"url": ..., "title": ..., "date_str": ...}
    """
    params = dict(MAIN_API_PARAMS)
    if page_id:
        params["pageId"] = page_id
    if page_no > 1:
        params["paramJson"] = json.dumps(
            {"pageNo": page_no, "pageSize": MAIN_ROWS_PER_PAGE}
        )
    qs = urllib.parse.urlencode(params)
    url = f"{MAIN_API_URL}?{qs}"

    headers = {
        "Referer": MAIN_BASE + referer,
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
    }
    text = fetch(url, headers=headers)
    data = json.loads(text)
    html = data.get("data", {}).get("html", "")
    return (parser or _parse_main_listing)(html)


def _extract_main_body(html: str) -> str:
    """Extract body text from a main MOFCOM article page.

    Body is in <div ergodic="article" class="art-con ..."> or <div class="art-con">.
    """
    # Try ergodic="article" first (most common)
    m = re.search(
        r'<div\s+ergodic="article"\s+class="art-con[^"]*">(.*?)</div>\s*(?:<section|<div\s+class="article-tool)',
        html,
        re.DOTALL,
    )
    if not m:
        # Fallback: art-con div
        m = re.search(
            r'<div\s+class="art-con[^"]*">\s*(?:<div\s+class="art-con-gonggao">)?\s*(.*?)</div>',
            html,
            re.DOTALL,
        )
    if not m:
        return ""

    content = m.group(1)
    # Clean HTML to text
    content = re.sub(r"<br\s*/?\s*>", "\n", content)
    content = re.sub(r"<p[^>]*>", "\n", content)
    content = re.sub(r"</p>", "", content)
    content = re.sub(r"<div[^>]*>", "\n", content)
    content = re.sub(r"</div>", "", content)
    text = re.sub(r"<[^>]+>", "", content)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n", "\n", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&#xa0;", " ")
        .replace("\u3000", " ")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
        .strip()
    )
    return text if len(text) > 20 else ""


def _extract_main_meta(html: str) -> dict:
    """Extract metadata from main MOFCOM article meta tags."""
    meta = {}
    for name in (
        "ArticleTitle", "PubDate", "ContentSource", "Keywords",
        "Description", "ColumnName",
    ):
        m = re.search(
            rf'<meta\s+name="{name}"\s+content="([^"]*)"',
            html,
            re.IGNORECASE,
        )
        if m:
            meta[name] = m.group(1).strip()
    return meta


def crawl_main_section(conn, fetch_bodies: bool = True, section_key: str = "zcfb",
                       section: dict = None):
    """Crawl one main-site column (政策发布 by default) via the jpaas listing API."""
    section = section or SECTIONS["zcfb"]
    section_name = section["name"]
    page_id = section.get("page_id", "")
    referer = section.get("referer", "/zwgk/zcfb/")
    log.info(f"--- Section: {section_name} ({section_key}, main site) ---")

    # First page to get total count
    try:
        items, total = _fetch_main_listing(1, page_id, referer)
    except Exception as e:
        log.error(f"Failed to fetch main listing page 1: {e}")
        return 0

    if total == 0:
        total = len(items) * 10  # estimate
    total_pages = (total + MAIN_ROWS_PER_PAGE - 1) // MAIN_ROWS_PER_PAGE
    log.info(f"  {total} documents across {total_pages} pages")

    all_items = list(items)

    # Incremental: stop once a full page is all already held (reverse-chron →
    # older held). MOFCOM_DEEP=1 forces a full walk.
    import os
    deep = os.environ.get("MOFCOM_DEEP") == "1"

    def _held(u):
        return bool(u) and conn.execute(
            "SELECT 1 FROM documents WHERE url = ? AND url != ''", (u,)).fetchone() is not None

    keep_walking = deep or (bool(all_items) and not all(_held(i["url"]) for i in all_items))
    for page in range(2, total_pages + 1):
        if not keep_walking:
            log.info(f"  page {page-1} all already held — stopping walk (older held)")
            break
        try:
            page_items, _ = _fetch_main_listing(page, page_id, referer)
            all_items.extend(page_items)
            if not deep and page_items and all(_held(i["url"]) for i in page_items):
                keep_walking = False
        except Exception as e:
            log.warning(f"  Failed page {page}: {e}")
        time.sleep(REQUEST_DELAY)

        if page % 20 == 0:
            log.info(f"  Listing progress: page {page}/{total_pages}, {len(all_items)} items")

    log.info(f"  Found {len(all_items)} document links")

    stored = 0
    bodies = 0
    for item in all_items:
        doc_url = item["url"]
        existing = conn.execute(
            "SELECT id, body_text_cn FROM documents WHERE url = ? AND url != ''", (doc_url,)
        ).fetchone()
        if existing and existing[1]:
            stored += 1
            continue

        doc_id = existing[0] if existing else next_id(conn)
        body_text = ""
        raw_html_path = ""
        doc_number = _extract_doc_number(item["title"])
        publisher = "商务部"
        keywords = ""
        date_published = item["date_str"]

        if fetch_bodies:
            try:
                doc_html = fetch(doc_url, headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                        "AppleWebKit/537.36"
                    ),
                })
                meta = _extract_main_meta(doc_html)
                body_text = _extract_main_body(doc_html)
                publisher = meta.get("ContentSource", publisher)
                keywords = meta.get("Keywords", "")
                if meta.get("PubDate"):
                    date_published = meta["PubDate"][:10]
                doc_number = doc_number or _extract_doc_number(
                    meta.get("ArticleTitle", "")
                )
                if doc_html:
                    raw_html_path = save_raw_html(SITE_KEY, doc_id, doc_html)
                    bodies += 1
            except Exception as e:
                log.warning(f"  Failed to fetch {doc_url}: {e}")
            time.sleep(REQUEST_DELAY)

        store_document(conn, SITE_KEY, {
            "id": doc_id,
            "title": item["title"],
            "document_number": doc_number,
            "publisher": publisher,
            "keywords": keywords,
            "date_written": _parse_date(date_published),
            "date_published": date_published,
            "body_text_cn": body_text,
            "url": doc_url,
            "classify_main_name": section_name,
            "raw_html_path": raw_html_path,
        })
        stored += 1

        if stored % 20 == 0:
            conn.commit()
            log.info(f"  Progress: {stored}/{len(all_items)} stored, {bodies} bodies")

    conn.commit()
    log.info(f"  Done: {stored} documents stored, {bodies} bodies fetched")
    return stored


# ====================================================================
# Export control subdomain — JSON API
# ====================================================================

EC_LIST_API = EC_BASE + "/edi_ecms_web_front/front/column/getColumnList"
EC_ZCFG_GN_API = EC_BASE + "/edi_ecms_web_front/front/column/getColumnListZcfgGn"


def _fetch_ec_list_page(column_id: int, page_num: int) -> tuple[list[dict], int, int]:
    """Fetch one page from the export control article list API.

    Returns (items, total, max_page_num).
    Each item: {"url": ..., "title": ..., "date_str": ..., "source": ...}
    """
    data = urllib.parse.urlencode({
        "pageNumber": page_num,
        "columnID": column_id,
        "title": "",
    }).encode("utf-8")

    req = urllib.request.Request(
        EC_LIST_API,
        data=data,
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )

    for attempt in range(3):
        try:
            resp = urllib.request.urlopen(req, timeout=20)
            text = resp.read().decode("utf-8", errors="replace")
            result = json.loads(text)
            break
        except Exception as e:
            if attempt < 2:
                time.sleep(2 ** attempt)
                log.warning(f"  Retry {attempt+1}/3 for EC list API col={column_id} p={page_num}: {e}")
            else:
                raise

    page_info = result.get("pageInfo", {})
    total = page_info.get("total", 0)
    max_page = page_info.get("maxPageNum", 1)
    rows = page_info.get("rows", [])

    items = []
    for row in rows:
        url = row.get("url", "")
        if url and not url.startswith("http"):
            url = EC_BASE + url
        pub_time = row.get("publishTimeStr", "")
        date_str = pub_time[:10] if pub_time else ""
        items.append({
            "url": url,
            "title": row.get("title", "").strip(),
            "date_str": date_str,
            "source": row.get("source", "").strip(),
        })

    return items, total, max_page


def _extract_ec_body(html: str) -> str:
    """Extract body text from an export control article detail page.

    Content is inline HTML inside <div class="bd"> after the <script> block.
    """
    # Find the <div class="bd"> content section
    bd_start = html.find('class="bd"')
    if bd_start == -1:
        return ""
    gt = html.find(">", bd_start)
    if gt == -1:
        return ""
    content_start = gt + 1

    # Find end: the disclaimer or next major section
    end_pos = -1
    for marker in ['class="u-disclaimer-box"', 'class="u-art-box-footer"',
                    '<div class="ft"', "<!-- /"]:
        pos = html.find(marker, content_start)
        if pos != -1 and (end_pos == -1 or pos < end_pos):
            end_pos = pos

    if end_pos == -1:
        end_pos = content_start + 50000

    content = html[content_start:end_pos]
    if not content.strip():
        return ""

    # Remove the inline <script> block
    content = re.sub(r"<script[^>]*>.*?</script>", "", content, flags=re.DOTALL)

    # Clean HTML to text
    content = re.sub(r"<br\s*/?\s*>", "\n", content)
    content = re.sub(r"<p[^>]*>", "\n", content)
    content = re.sub(r"</p>", "", content)
    content = re.sub(r"<div[^>]*>", "\n", content)
    content = re.sub(r"</div>", "", content)
    text = re.sub(r"<[^>]+>", "", content)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n", "\n", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&#xa0;", " ")
        .replace("\u3000", " ")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
        .strip()
    )
    return text if len(text) > 20 else ""


def _extract_ec_meta(html: str) -> dict:
    """Extract JS variable metadata from export control article page."""
    meta = {}
    for var_name in ("title", "source", "publishTime", "articleId", "siteId",
                     "subTitle", "articleType", "infoType"):
        m = re.search(
            rf"var\s+{var_name}\s*=\s*'([^']*)'",
            html,
        )
        if m:
            meta[var_name] = m.group(1).strip()
    return meta


_EC_MOJIBAKE = re.compile(r"\?{3,}")
_CJK = re.compile(r"[\u4e00-\u9fff]")


def _best_ec_title(meta: dict, listing_title: str) -> str:
    """Prefer the ARTICLE page's `var title` over the listing's.

    The export-control LISTING endpoint serves some titles with every CJK
    character replaced by a literal ASCII "?" (0x3f — not U+FFFD, so it is not our
    decoding). 725 stored rows were destroyed that way before this was found, and
    they kept arriving at 113-186/yr. The article page is clean, which is why the
    BODIES were always intact, and `_extract_ec_meta` already parses its
    `var title` for other fields. So take the article title whenever it is usable
    and fall back to the listing only when the page gave us nothing — which is the
    case for a DELISTED article, whose page is now just the portal shell.
    Repair for rows stored before this fix:
    scripts/rnd/backfill/repair_mofcom_titles.py
    """
    t = (meta.get("title") or "").strip()
    if t and not _EC_MOJIBAKE.search(t) and _CJK.search(t):
        return t
    return listing_title


def crawl_ec_list_section(conn, section_key: str, section: dict,
                          fetch_bodies: bool = True):
    """Crawl an export control paginated list section (news, FAQ, etc.)."""
    name = section["name"]
    column_id = section["column_id"]
    log.info(f"--- Section: {name} ({section_key}, columnID={column_id}) ---")

    try:
        items, total, max_page = _fetch_ec_list_page(column_id, 1)
    except Exception as e:
        log.error(f"Failed to fetch EC list col={column_id} page 1: {e}")
        return 0

    log.info(f"  {total} articles across {max_page} pages")

    all_items = list(items)
    for page in range(2, max_page + 1):
        try:
            page_items, _, _ = _fetch_ec_list_page(column_id, page)
            all_items.extend(page_items)
        except Exception as e:
            log.warning(f"  Failed page {page}: {e}")
        time.sleep(REQUEST_DELAY)

    log.info(f"  Found {len(all_items)} article links")

    stored = 0
    bodies = 0
    for item in all_items:
        doc_url = item["url"]
        if not doc_url:
            continue

        existing = conn.execute(
            "SELECT id, body_text_cn FROM documents WHERE url = ? AND url != ''", (doc_url,)
        ).fetchone()
        if existing and existing[1]:
            stored += 1
            continue

        doc_id = existing[0] if existing else next_id(conn)
        body_text = ""
        raw_html_path = ""
        meta = {}          # per-row: a failed fetch must not leak the previous row's meta
        publisher = item.get("source") or "商务部"
        date_published = item["date_str"]

        if fetch_bodies:
            try:
                doc_html = fetch(doc_url)
                meta = _extract_ec_meta(doc_html)
                body_text = _extract_ec_body(doc_html)
                publisher = meta.get("source", publisher)
                if meta.get("publishTime"):
                    date_published = meta["publishTime"][:10]
                if doc_html:
                    raw_html_path = save_raw_html(SITE_KEY, doc_id, doc_html)
                    bodies += 1
            except Exception as e:
                log.warning(f"  Failed to fetch {doc_url}: {e}")
            time.sleep(REQUEST_DELAY)

        store_document(conn, SITE_KEY, {
            "id": doc_id,
            "title": _best_ec_title(meta, item["title"]),
            "document_number": _extract_doc_number(_best_ec_title(meta, item["title"])),
            "publisher": publisher,
            "date_written": _parse_date(date_published),
            "date_published": date_published,
            "body_text_cn": body_text,
            "url": doc_url,
            "classify_main_name": name,
            "raw_html_path": raw_html_path,
        })
        stored += 1

        if stored % 20 == 0:
            conn.commit()
            log.info(f"  Progress: {stored}/{len(all_items)} stored, {bodies} bodies")

    conn.commit()
    log.info(f"  Done: {stored} documents stored, {bodies} bodies fetched")
    return stored


def crawl_ec_zcfg_section(conn, fetch_bodies: bool = True):
    """Crawl the export control policy/regulation catalog.

    Uses the getColumnListZcfgGn API which returns all domestic policies
    organized by sub-category (laws, regulations, normative docs, control lists).
    """
    name = "出口管制-政策法规"
    log.info(f"--- Section: {name} (ec_zcfg) ---")

    # Fetch domestic policy catalog
    data = urllib.parse.urlencode({"parentId": 11}).encode("utf-8")
    req = urllib.request.Request(
        EC_ZCFG_GN_API,
        data=data,
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )

    try:
        resp = urllib.request.urlopen(req, timeout=20)
        text = resp.read().decode("utf-8", errors="replace")
        result = json.loads(text)
    except Exception as e:
        log.error(f"Failed to fetch EC zcfg catalog: {e}")
        return 0

    # Parse nested structure: gnInfoLists -> [{ name, datas: [{title, url, ...}] }]
    all_items = []
    for category in result.get("gnInfoLists", []):
        cat_name = category.get("name", "")
        for article in category.get("datas", []):
            url = article.get("url", "")
            if url and not url.startswith("http"):
                url = EC_BASE + url
            pub_time = article.get("publishTimeStr", "")
            date_str = pub_time[:10] if pub_time else ""
            all_items.append({
                "url": url,
                "title": article.get("title", "").strip(),
                "date_str": date_str,
                "sub_category": cat_name,
                "sub_title": (article.get("subTitle") or "").strip(),
            })

    # Also fetch sanction list items if present
    for item in result.get("sanctionList", []):
        # These are just category headers, not individual documents
        pass

    log.info(f"  Found {len(all_items)} policy/regulation documents")

    stored = 0
    bodies = 0
    for item in all_items:
        doc_url = item["url"]
        if not doc_url:
            continue

        existing = conn.execute(
            "SELECT id, body_text_cn FROM documents WHERE url = ? AND url != ''", (doc_url,)
        ).fetchone()
        if existing and existing[1]:
            stored += 1
            continue

        doc_id = existing[0] if existing else next_id(conn)
        body_text = ""
        raw_html_path = ""
        meta = {}          # per-row: a failed fetch must not leak the previous row's meta
        publisher = "商务部"
        date_published = item["date_str"]

        if fetch_bodies:
            try:
                doc_html = fetch(doc_url)
                meta = _extract_ec_meta(doc_html)
                body_text = _extract_ec_body(doc_html)
                publisher = meta.get("source", publisher)
                if meta.get("publishTime"):
                    date_published = meta["publishTime"][:10]
                if doc_html:
                    raw_html_path = save_raw_html(SITE_KEY, doc_id, doc_html)
                    bodies += 1
            except Exception as e:
                log.warning(f"  Failed to fetch {doc_url}: {e}")
            time.sleep(REQUEST_DELAY)

        store_document(conn, SITE_KEY, {
            "id": doc_id,
            "title": _best_ec_title(meta, item["title"]),
            "document_number": _extract_doc_number(_best_ec_title(meta, item["title"])),
            "publisher": publisher,
            "date_written": _parse_date(date_published),
            "date_published": date_published,
            "body_text_cn": body_text,
            "url": doc_url,
            "classify_main_name": name,
            "classify_genre_name": item.get("sub_category", ""),
            "raw_html_path": raw_html_path,
        })
        stored += 1

        if stored % 10 == 0:
            conn.commit()
            log.info(f"  Progress: {stored}/{len(all_items)} stored, {bodies} bodies")

    conn.commit()
    log.info(f"  Done: {stored} documents stored, {bodies} bodies fetched")
    return stored


# ====================================================================
# Orchestration
# ====================================================================


# ====================================================================
# 新闻发布会 (例行新闻发布会) — the column lists CONFERENCES, not articles
# ====================================================================
# Measured 2026-11-30 from the droplet, pageId 8b2070bd… (489 rows, 2006-):
#   * rows carry NO [date] span, so _parse_main_listing (which requires one) parses
#     every page to 0 rows. The date is in the title: 商务部召开例行新闻发布会（2026年6月25日）.
#     Rows from 2007 say only （12月13日）, so the year comes from the URL's /art/<YYYY>/.
#   * three URL shapes, three body templates:
#       /xwfbzt/<y>/<slug>/index.html   mini-site; the transcript is a <table> inside
#                                       <div class="art-con"> on that page itself
#       /lsxwfbh/art/2023/art_<hex>.html  the 2008-2022 archive, RE-POSTED in 2023: the
#                                       page holds only an <iframe src=/cms_files/
#                                       filemanager/xwfbhzhibo/zhibo_<n>.html>, which is
#                                       where the text is
#       /xwfb/lxxwfbh/art/2007/…        an ordinary article (art-con)
#   * TRAP: the /lsxwfbh/ URL year (2023) and the pages' <meta PubDate> (2024-06-05, the
#     migration) are REPOST dates. Only the title's date is the conference date, so a
#     PubDate never overrides it here (crawl_main_section lets PubDate win).
PRESS_ROW_RE = re.compile(r'<a\s+href="([^"]+)"[^>]*title="([^"]+)"', re.S)
_FULL_DATE_RE = re.compile(r"[（(](\d{4})年(\d{1,2})月(\d{1,2})日[）)]")
_MD_DATE_RE = re.compile(r"[（(](\d{1,2})月(\d{1,2})日[）)]")
_ZHIBO_RE = re.compile(r'<iframe[^>]+src="([^"]*/xwfbhzhibo/[^"]+)"', re.I)


def press_date(title: str, url: str) -> str:
    m = _FULL_DATE_RE.search(title)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    md, y = _MD_DATE_RE.search(title), re.search(r"/(?:art|xwfbzt)/(\d{4})/", url)
    if md and y:
        return f"{y.group(1)}-{int(md.group(1)):02d}-{int(md.group(2)):02d}"
    return ""


def parse_press_listing(html: str) -> tuple[list[dict], int]:
    items = []
    for href, title in PRESS_ROW_RE.findall(html):
        url = href if href.startswith("http") else MAIN_BASE + href
        url = url.replace("http://www.mofcom.gov.cn", MAIN_BASE)
        title = re.sub(r"\s*[\r\n]+\s*", "", title).strip()
        items.append({"url": url, "title": title, "date_str": press_date(title, url)})
    total = re.search(r'count="(\d+)"', html)
    return items, int(total.group(1)) if total else 0


def press_body(html: str, fetcher=None) -> str:
    """Transcript text of one conference page. `fetcher(url)->html` is used only
    for the archive's iframe; pass None to stay offline (tests)."""
    m = _ZHIBO_RE.search(html)
    if m and fetcher is not None:
        inner = fetcher(urllib.parse.urljoin(MAIN_BASE + "/", m.group(1)))
        b = html_to_text(inner[inner.lower().find("<body"):] if "<body" in inner.lower() else inner)
        if len(b) > 200:
            return b
    text = div_text(html, r"\bart-con\b")
    text = text.replace("手动刷新", "").strip()
    if len(text) > 200:
        return text
    return _extract_main_body(html)


def crawl_press_section(conn, section_key: str, section: dict, fetch_bodies: bool = True,
                        max_pages: int = 0) -> int:
    """Walk the 新闻发布会 column. Incremental by default (stop after an all-held
    page); MOFCOM_DEEP=1 or max_pages walks further."""
    import os
    name, page_id = section["name"], section["page_id"]
    referer = section.get("referer", "/xwfbh/index.html")
    deep = os.environ.get("MOFCOM_DEEP") == "1"
    log.info(f"--- Section: {name} ({section_key}, press mini-sites) ---")

    def _held(u):
        return conn.execute("SELECT 1 FROM documents WHERE url = ? AND url != '' "
                            "AND body_text_cn != ''", (u,)).fetchone() is not None

    items, total = _fetch_main_listing(1, page_id, referer, parser=parse_press_listing)
    pages = max(1, (total + MAIN_ROWS_PER_PAGE - 1) // MAIN_ROWS_PER_PAGE)
    limit = pages if deep else (max_pages or pages)
    log.info(f"  {total} conferences across {pages} pages (walking up to {limit})")
    walk = list(items)
    page = 1
    while page < limit and (deep or max_pages or not all(_held(i["url"]) for i in items)):
        page += 1
        time.sleep(REQUEST_DELAY)
        try:
            items, _ = _fetch_main_listing(page, page_id, referer, parser=parse_press_listing)
        except Exception as e:  # noqa: BLE001
            log.warning(f"  page {page}: {e}")
            continue
        walk.extend(items)
    stored = bodies = 0
    ua = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
    for item in walk:
        if _held(item["url"]):
            continue
        existing = conn.execute("SELECT id FROM documents WHERE url = ? AND url != ''",
                                (item["url"],)).fetchone()
        doc_id = existing[0] if existing else next_id(conn)
        body, raw = "", ""
        if fetch_bodies:
            try:
                html = fetch(item["url"], headers=ua)
                body = press_body(html, fetcher=lambda u: fetch(u, headers=ua))
                raw = save_raw_html(SITE_KEY, doc_id, html) if html else ""
            except Exception as e:  # noqa: BLE001
                log.warning(f"  Failed to fetch {item['url']}: {e}")
            time.sleep(REQUEST_DELAY)
        store_document(conn, SITE_KEY, {
            "id": doc_id, "title": item["title"], "publisher": "商务部",
            "date_written": _parse_date(item["date_str"]), "date_published": item["date_str"],
            "body_text_cn": body, "url": item["url"], "classify_main_name": name,
            "raw_html_path": raw,
        })
        stored += 1
        bodies += bool(body)
        if stored % 20 == 0:
            conn.commit()
            log.info(f"  Progress: {stored} stored, {bodies} with transcript")
    conn.commit()
    log.info(f"  Done: {stored} conferences stored, {bodies} with transcript")
    return stored


def crawl_all(conn, sections: dict = None, fetch_bodies: bool = True,
              max_pages: int = 0):
    """Crawl all (or specified) MOFCOM sections."""
    if sections is None:
        sections = SECTIONS

    store_site(conn, SITE_KEY, SITE_CFG)
    total = 0

    for key, section in sections.items():
        source = section["source"]
        if source == "main":
            total += crawl_main_section(conn, fetch_bodies, key, section)
        elif source == "press":
            total += crawl_press_section(conn, key, section, fetch_bodies, max_pages=max_pages)
        elif source == "ec_list":
            total += crawl_ec_list_section(conn, key, section, fetch_bodies)
        elif source == "ec_zcfg":
            total += crawl_ec_zcfg_section(conn, fetch_bodies)
        time.sleep(REQUEST_DELAY)

    log.info(f"=== MOFCOM total: {total} documents ===")


def main():
    parser = argparse.ArgumentParser(description="MOFCOM / Export Control Crawler")
    parser.add_argument(
        "--section",
        choices=list(SECTIONS.keys()),
        help="Crawl only this section",
    )
    parser.add_argument(
        "--stats", action="store_true", help="Show database stats"
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="List URLs without fetching bodies",
    )
    parser.add_argument(
        "--db",
        type=str,
        help="Path to SQLite database (default: documents.db)",
    )
    parser.add_argument(
        "--max-pages", type=int, default=0,
        help="新闻发布会 only: walk this many listing pages regardless of what is held "
             "(backfill; 33 pages = the whole column). Default: incremental",
    )
    args = parser.parse_args()

    conn = init_db(Path(args.db) if args.db else None)

    if args.stats:
        show_stats(conn)
        conn.close()
        return

    sections = {args.section: SECTIONS[args.section]} if args.section else None
    crawl_all(conn, sections, fetch_bodies=not args.list_only, max_pages=args.max_pages)
    show_stats(conn)
    conn.close()


if __name__ == "__main__":
    main()
