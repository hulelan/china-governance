"""
Ministry of Industry and Information Technology (工信部) crawler.

Crawls policy documents from www.miit.gov.cn via the site's Elasticsearch-based
search API (search-front-server/api/search/info). The listing pages redirect
to a JS search interface, so we use the API directly.

Sections crawled (by category ID):
  - wjfb:   文件发布    (Document releases, category=51)
  - zcfb:   政策发布    (Policy releases, category=183)
  - zcjd:   政策解读    (Policy interpretations, category=163)

Known quirk: the Elasticsearch API frequently TIMES OUT from US IPs. Run this
from the droplet (NYC) for a reliable full crawl, or expect intermittent
failures locally. (Largest section is wjfb, ~2,600 docs.)

Usage:
    python -m crawlers.miit                    # Crawl all sections
    python -m crawlers.miit --section wjfb     # Crawl only document releases
    python -m crawlers.miit --stats            # Show database stats
    python -m crawlers.miit --list-only        # List URLs without fetching
"""

import argparse
import json
import re
import time
import urllib.parse
from datetime import datetime, timezone, timedelta
from pathlib import Path

from crawlers.press_text import html_to_text
from crawlers.base import (
    REQUEST_DELAY,
    add_body_ledger_args,
    apply_body_ledger_args,
    body_fetch_blocked,
    fetch,
    fetch_json,
    init_db,
    log,
    next_id,
    note_body_attempt,
    save_raw_html,
    show_stats,
    store_document,
    store_site,
)

SITE_KEY = "miit"
SITE_CFG = {
    "name": "Ministry of Industry and Information Technology",
    "base_url": "https://www.miit.gov.cn",
    "admin_level": "central",
}

CST = timezone(timedelta(hours=8))

API_BASE = "https://www.miit.gov.cn/search-front-server/api/search/info"
WEBSITE_ID = "110000000000000"

SECTIONS = {
    "wjfb": {
        "name": "文件发布",
        "category": "51",
    },
    "zcfb": {
        "name": "政策发布",
        "category": "183",
    },
    "zcjd": {
        "name": "政策解读",
        "category": "163",
    },
}


def _parse_date(date_str: str) -> int:
    """Convert date string to Unix timestamp at midnight CST."""
    date_str = date_str.strip()[:10]
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=CST)
        return int(dt.timestamp())
    except ValueError:
        return 0


def _search_api(category: str, page: int, per_page: int = 15) -> dict:
    """Call MIIT search API and return parsed JSON."""
    url = (
        f"{API_BASE}?websiteid={WEBSITE_ID}"
        f"&category={category}&pg={per_page}&p={page}&q="
    )
    return fetch_json(url, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    })


def _parse_api_results(data: dict) -> list[dict]:
    """Parse search API results into item dicts."""
    items = []
    sr = data.get("data", {}).get("searchResult", {})
    for r in sr.get("dataResults", []):
        d = r.get("data", {})
        title = d.get("title", "").strip()
        url = d.get("url", "").strip()
        date_str = d.get("jsearch_date", "")[:10]

        if not title or not url:
            continue

        # Normalize relative URLs
        if url.startswith("/"):
            url = f"https://www.miit.gov.cn{url}"
        elif not url.startswith("http"):
            url = f"https://www.miit.gov.cn/{url}"

        items.append({
            "url": url,
            "title": title,
            "date_str": date_str,
        })
    return items


def _extract_body(html: str) -> str:
    """Extract body text from MIIT article page."""
    # Try xxgk-detail format first (div.xxgk-con or similar)
    for selector in ['class="xxgk_con"', 'class="article_con"', 'id="con_con"',
                      'class="cntent_con_box"', 'class="page-content"',
                      'class="con_text"', 'class="content"']:
        pos = html.find(selector)
        if pos != -1:
            gt = html.find(">", pos)
            if gt == -1:
                continue
            content_start = gt + 1
            end_pos = len(html)
            for marker in ['<div class="page', '<div class="share', '<div class="bot',
                            '<script', '<!-- footer', '<div class="foot']:
                mp = html.find(marker, content_start)
                if mp != -1 and mp < end_pos:
                    end_pos = mp
            content = html[content_start:end_pos]
            text = _clean_html(content)
            if text:
                return text

    # Fallback: find the largest text block in the page
    return ""


def _clean_html(content: str) -> str:
    """Strip HTML tags and normalize whitespace."""
    if not content.strip():
        return ""
    content = re.sub(r"<br\s*/?\s*>", "\n", content)
    content = re.sub(r"<p[^>]*>", "\n", content)
    content = re.sub(r"</p>", "", content)
    content = re.sub(r"<div[^>]*>", "\n", content)
    content = re.sub(r"</div>", "", content)
    content = re.sub(r"<img[^>]*>", "", content)
    text = re.sub(r"<[^>]+>", "", content)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n", "\n", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("\u3000", " ")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
        .strip()
    )
    return text if len(text) > 20 else ""


def _extract_meta(html: str) -> dict:
    """Extract metadata from MIIT article page."""
    meta = {}
    for name in ("ArticleTitle", "PubDate", "ContentSource", "Keywords"):
        m = re.search(
            rf'<meta\s+name=["\']?{name}["\']?\s+content=["\']([^"\']*)["\']',
            html, re.IGNORECASE,
        )
        if m:
            meta[name] = m.group(1).strip()
    return meta


def _extract_doc_number(body_text: str) -> str:
    """Extract document number from body text."""
    head = body_text[:500]
    m = re.search(
        r"([\u4e00-\u9fff]+[\u3014\u3008\u300a\uff08\u2018\u301a〔]"
        r"(?:19|20)\d{2}"
        r"[\u3015\u3009\u300b\uff09\u2019\u301b〕]"
        r"\d+号)",
        head,
    )
    return m.group(1) if m else ""


def crawl_section(conn, section_key: str, section: dict, fetch_bodies: bool = True):
    """Crawl a single MIIT section via search API."""
    name = section["name"]
    category = section["category"]
    log.info(f"--- Section: {name} ({section_key}, category={category}) ---")

    # Incremental: stop once a full page's docs are all already held (reverse-chron
    # → older held). MIIT is slow from NYC (~11s/page), so re-walking all history
    # times out; this fetches only recent pages. MIIT_DEEP=1 forces a full walk.
    import os
    deep = os.environ.get("MIIT_DEEP") == "1"

    def _held(u):
        return conn.execute("SELECT 1 FROM documents WHERE url = ? AND url != ''", (u,)).fetchone() is not None

    all_items = []
    page = 1
    max_pages = 200  # Safety limit

    while page <= max_pages:
        try:
            data = _search_api(category, page)
            page_items = _parse_api_results(data)
            if not page_items:
                break
            all_items.extend(page_items)
            if not deep and all(_held(i["url"]) for i in page_items):
                log.info(f"  page {page} all already held — stopping (older held)")
                break
            if page % 10 == 0:
                log.info(f"  Page {page}: {len(all_items)} items so far")
        except Exception as e:
            log.warning(f"  Failed page {page}: {e}")
            break
        page += 1
        time.sleep(REQUEST_DELAY)

    # Deduplicate by URL
    seen = set()
    unique_items = []
    for item in all_items:
        if item["url"] not in seen:
            seen.add(item["url"])
            unique_items.append(item)
    all_items = unique_items

    log.info(f"  Found {len(all_items)} unique document links across {page-1} pages")

    stored = 0
    bodies = 0
    skipped = 0
    skipped_ledger = 0
    for item in all_items:
        doc_url = item["url"]

        # Skip external URLs (some results link to subdomain sites)
        if "miit.gov.cn" not in doc_url:
            continue

        existing = conn.execute(
            "SELECT id, body_text_cn FROM documents WHERE url = ? AND url != ''", (doc_url,)
        ).fetchone()
        if existing and existing[1]:
            skipped += 1
            continue

        # Stored but BODILESS. Without the ledger this row is re-fetched every
        # night forever and the HTTP fetch is paid before the extraction fails.
        # Measured 2026-10-08: 3,841 of miit's saved files are 42 bytes of
        # "信息模板页面配置实体不能为空" — the CMS refusing a datacenter IP — and
        # 1,527 have no saved HTML at all; 3 of 5,149 bodiless rows gained a body
        # in 14 nights. body_fetch_blocked is READ-ONLY and we `continue` without
        # touching `documents`, so the skip path never rewrites a wide row.
        # Reversible: `scripts/body_ledger.py --requeue anti_bot_stub` once a
        # residential/HK vantage exists, or `--retry-bodies`.
        if existing and body_fetch_blocked(conn, existing[0]):
            skipped += 1
            skipped_ledger += 1
            continue

        doc_id = existing[0] if existing else next_id(conn)
        body_text = ""
        raw_html_path = ""
        doc_number = ""
        publisher = "工业和信息化部"
        date_published = item["date_str"]
        title = item["title"]

        doc_html = None
        fetch_error = None
        if fetch_bodies:
            try:
                doc_html = fetch(doc_url, headers={
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                })
                meta = _extract_meta(doc_html)
                body_text = _extract_body(doc_html)
                doc_number = _extract_doc_number(body_text) if body_text else ""
                if meta.get("ArticleTitle"):
                    title = meta["ArticleTitle"]
                if meta.get("ContentSource"):
                    publisher = meta["ContentSource"]
                if meta.get("PubDate"):
                    date_published = meta["PubDate"][:10]
                if doc_html:
                    raw_html_path = save_raw_html(SITE_KEY, doc_id, doc_html)
                    bodies += 1
            except Exception as e:
                fetch_error = e
                log.warning(f"  Failed to fetch {doc_url}: {e}")
            time.sleep(REQUEST_DELAY)

        row_written = store_document(conn, SITE_KEY, {
            "id": doc_id,
            "title": title,
            "document_number": doc_number,
            "publisher": publisher,
            "date_written": _parse_date(date_published),
            "date_published": date_published,
            "body_text_cn": body_text,
            "url": doc_url,
            "classify_main_name": name,
            "raw_html_path": raw_html_path,
            "keywords": "",
        })

        # Ledger the body-fetch outcome, AFTER the row is known to be ours:
        # store_document returns False when the id belongs to a different
        # site_key, and a ledger entry keyed on someone else's document
        # would block THEIR body fetch. A body clears any entry; no body
        # records a reason and bumps the attempt counter, so this row stops
        # being paid for after BODY_MAX_ATTEMPTS.
        if fetch_bodies and row_written:
            note_body_attempt(conn, doc_id, SITE_KEY, body=body_text,
                              html=doc_html, title=title, url=doc_url,
                              fetch_error=fetch_error)

        stored += 1

        if stored % 20 == 0:
            conn.commit()
            log.info(f"  Progress: {stored} stored, {bodies} bodies, {skipped} skipped")

    conn.commit()
    log.info(f"  Done: {stored} stored, {bodies} bodies, {skipped} skipped"
             + (f" ({skipped_ledger} by body ledger)" if skipped_ledger else ""))
    return stored



# ====================================================================
# 新闻发布会 columns (added 2026-11-30) — jpaas column walk, not the search API
# ====================================================================
# /xwfb/xwfbh/ is four sub-columns, each a 5.5 KB script-rendered shell whose rows
# come from the jpaas "unit" endpoint named in its <script queryData=…> (webId +
# tplSetId + tagId '列表_1_list' + pageId = the column's ColId). Measured from the
# droplet 2026-11-30: 62 + 96 + 25 + 77 = 260 conferences, 2014-12 onward, article
# bodies 6-12k chars (the search API's three categories never list them; 9 of 22
# on the hub page were held only incidentally). Rows of one column may link into
# ANOTHER column (/xwfb/bldhd/…), and some hrefs are http://, so URLs are normalised
# to https before the held check.
COLUMN_API = "https://www.miit.gov.cn/api-gateway/jpaas-publish-server/front/page/build/unit"
COLUMN_QUERY = {"parseType": "buildstatic", "webId": "8d828e408d90447786ddbe128d495e9e",
                "tplSetId": "209741b2109044b5b7695700b2bec37e", "pageType": "column",
                "tagId": "列表_1_list", "editType": "null"}
COLUMN_PAGE_SIZE = 20
COLUMN_SECTIONS = {
    "xwfbh_bu": {"name": "部新闻发布会", "page_id": "270cbe40cc2f4ee382eab4ce8bd79132",
                 "path": "/xwfb/xwfbh/bxwfbh/"},
    "xwfbh_gxb": {"name": "国新办新闻发布会", "page_id": "102b7ee752a6431fb611e2aacd379517",
                  "path": "/xwfb/xwfbh/gxbxwfbh/"},
    "xwfbh_cfh": {"name": "国务院政策例行吹风会", "page_id": "6e7bba9b2de44b539f420fd639d1ecda",
                  "path": "/xwfb/xwfbh/gwyzclxcfh/"},
    "xwfbh_qt": {"name": "其他新闻发布会", "page_id": "e4dc7a82bb5a4705ad50ed6df18594e6",
                 "path": "/xwfb/xwfbh/qtxwfbh/"},
}
# Also visible through SECTIONS (with a `path`), so the section registry
# (scripts/build_section_registry.py reads SECTIONS by shape) lists the columns.
SECTIONS.update(COLUMN_SECTIONS)
_COLUMN_ROW_RE = re.compile(
    r'<a\s+href="([^"]+)"[^>]*>([^<]+)</a>\s*<span\s+class="list-time">\s*(\d{4}-\d{2}-\d{2})')
_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")


def parse_column_unit(html: str) -> tuple[list[dict], int]:
    """jpaas unit HTML -> ([{url, title, date_str}], total). Pure; pinned by tests."""
    items = []
    for href, title, date_str in _COLUMN_ROW_RE.findall(html):
        url = href if href.startswith("http") else "https://www.miit.gov.cn" + href
        url = url.replace("http://www.miit.gov.cn", "https://www.miit.gov.cn")
        items.append({"url": url, "title": title.strip(), "date_str": date_str})
    m = re.search(r'count="(\d+)"', html)
    return items, int(m.group(1)) if m else 0


_VIPCHAT_RE = re.compile(r'<iframe[^>]+src="(/vipchatfront/[^"]+)"', re.I)


def vipchat_url(html: str) -> str:
    """Pre-2023 conference pages are a 2-line stub ("…进行了图文直播") around an
    <iframe src=/vipchatfront/home/site/1/<n>/index.html>, where the transcript is
    (89 of 260 conferences, measured 2026-11-30)."""
    m = _VIPCHAT_RE.search(html)
    return "https://www.miit.gov.cn" + m.group(1) if m else ""


def vipchat_transcript(html: str) -> str:
    """Text of a /vipchatfront/ live page from its 直播文字实录 tab onward."""
    text = html_to_text(html[html.lower().find("<body"):] if "<body" in html.lower() else html)
    i = text.find("直播文字实录")
    if i >= 0:
        text = text[i + len("直播文字实录"):]
    lines = text.split("\n")
    while lines and re.fullmatch(r"[\s|]*(?:(?:正序|倒序|手动刷新|自动刷新[:：]?|\d+秒)[\s|]*)*", lines[0]):
        lines.pop(0)                       # the tab's sort / refresh controls
    text = "\n".join(lines).strip()
    return text if len(text) > 200 else ""


def _column_page(section: dict, page: int) -> tuple[list[dict], int]:
    q = dict(COLUMN_QUERY, pageId=section["page_id"],
             paramJson=json.dumps({"pageNo": page, "pageSize": COLUMN_PAGE_SIZE}))
    text = fetch(COLUMN_API + "?" + urllib.parse.urlencode(q), headers={
        "User-Agent": _UA, "Referer": "https://www.miit.gov.cn" + section["path"] + "index.html"})
    return parse_column_unit(json.loads(text).get("data", {}).get("html", ""))


def crawl_column_section(conn, section_key: str, section: dict, fetch_bodies: bool = True,
                         max_pages: int = 0) -> int:
    """One 新闻发布会 column. Nightly walks page 1 (20 rows, i.e. months of
    conferences); --max-pages N walks deeper (the whole column is <= 5 pages)."""
    name = section["name"]
    log.info(f"--- Section: {name} ({section_key}, jpaas column) ---")
    items, total = _column_page(section, 1)
    pages = max(1, -(-total // COLUMN_PAGE_SIZE))
    for page in range(2, min(pages, max_pages or 1) + 1):
        time.sleep(REQUEST_DELAY)
        items += _column_page(section, page)[0]
    log.info(f"  {total} listed, {len(items)} rows read")

    def _held(u):
        return conn.execute(
            "SELECT 1 FROM documents WHERE url != '' AND url IN (?, ?) AND body_text_cn != ''",
            (u, u.replace("https://", "http://"))).fetchone() is not None

    stored = bodies = 0
    for it in items:
        if _held(it["url"]):
            continue
        existing = conn.execute("SELECT id FROM documents WHERE url != '' AND url IN (?, ?)",
                                (it["url"], it["url"].replace("https://", "http://"))).fetchone()
        doc_id = existing[0] if existing else next_id(conn)
        body, raw, meta = "", "", {}
        if fetch_bodies:
            try:
                html = fetch(it["url"], headers={"User-Agent": _UA})
                body, meta = _extract_body(html), _extract_meta(html)
                vc = vipchat_url(html) if len(body) < 500 else ""
                if vc:
                    time.sleep(REQUEST_DELAY)
                    body = vipchat_transcript(fetch(vc, headers={"User-Agent": _UA})) or body
                raw = save_raw_html(SITE_KEY, doc_id, html) if html else ""
            except Exception as e:  # noqa: BLE001
                log.warning(f"  Failed to fetch {it['url']}: {e}")
            time.sleep(REQUEST_DELAY)
        store_document(conn, SITE_KEY, {
            "id": doc_id, "title": it["title"], "publisher": "工业和信息化部",
            "date_written": _parse_date(it["date_str"]), "date_published": it["date_str"],
            "body_text_cn": body, "url": it["url"], "classify_main_name": name,
            "keywords": meta.get("Keywords", "") if isinstance(meta, dict) else "",
            "raw_html_path": raw,
        })
        stored += 1
        bodies += bool(body)
        if stored % 20 == 0:
            conn.commit()
    conn.commit()
    log.info(f"  Done: {stored} stored, {bodies} with body")
    return stored


def crawl_all(conn, sections: dict = None, fetch_bodies: bool = True, max_pages: int = 0):
    """Crawl all (or specified) MIIT sections (search-API categories + press columns)."""
    if sections is None:
        sections = SECTIONS

    store_site(conn, SITE_KEY, SITE_CFG)
    total = 0
    for key, section in sections.items():
        try:
            if key in COLUMN_SECTIONS:
                total += crawl_column_section(conn, key, section, fetch_bodies, max_pages)
            else:
                total += crawl_section(conn, key, section, fetch_bodies)
        except Exception as e:  # noqa: BLE001  one column failing must not stop the rest
            log.error(f"  section {key} failed: {e}")
        time.sleep(REQUEST_DELAY)

    log.info(f"=== MIIT total: {total} documents ===")


def main():
    parser = argparse.ArgumentParser(description="MIIT Policy Crawler")
    parser.add_argument("--section", choices=list(SECTIONS),
                        help="Crawl only this section")
    parser.add_argument("--stats", action="store_true", help="Show database stats")
    parser.add_argument("--list-only", action="store_true",
                        help="List URLs without fetching bodies")
    add_body_ledger_args(parser)
    parser.add_argument("--db", type=str,
                        help="Path to SQLite database (default: documents.db)")
    parser.add_argument("--max-pages", type=int, default=0,
                        help="新闻发布会 columns: walk N pages of 20 (backfill; default 1)")
    args = parser.parse_args()
    apply_body_ledger_args(args)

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
