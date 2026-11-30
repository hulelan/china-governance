"""
State Council (国务院) crawler.

Crawls policy documents from www.gov.cn. Uses the static JSON feed at
/zhengce/zuixin/ZUIXINZHENGCE.json as the primary listing source, then
fetches individual document pages for body text and structured metadata.

Two document templates exist:
  - Template A: /zhengce/content/YYYYMM/content_NNN.htm (formal State Council docs)
    Has structured metadata table with 发文字号, 发文机关, 主题分类, etc.
  - Template B: /zhengce/YYYYMM/content_NNN.htm (general policy articles)
    Has h1#ti title, div.pages-date, but no metadata table.
  Both share #UCAP-CONTENT for body text and <meta> tags in <head>.

Usage:
    python -m crawlers.gov                  # Crawl every feed in FEEDS (政策文件, 要闻, 新闻发布)
    python -m crawlers.gov --feed yaowen    # One feed only
    python -m crawlers.gov --stats          # Show database stats
    python -m crawlers.gov --list-only      # List document URLs without fetching bodies
"""

import argparse
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from crawlers.press_text import div_text
from crawlers.base import (
    REQUEST_DELAY,
    fetch,
    fetch_json,
    init_db,
    log,
    next_id,
    save_raw_html,
    show_stats,
    store_document,
    store_site,
)

SITE_KEY = "gov"
SITE_CFG = {
    "name": "State Council",
    "base_url": "https://www.gov.cn",
    "admin_level": "central",
}

# The "latest policies" rolling feed — recent docs only, NO history.
JSON_FEED_URL = "https://www.gov.cn/zhengce/zuixin/ZUIXINZHENGCE.json"

# Every gov.cn list page is filled by a static JSON file of the SAME shape
# ([{TITLE, URL, DOCRELPUBTIME}, ...]); the list page's own HTML carries no articles
# (it is ~20 KB of shell, which is why a generic link-lister sees "8 articles" that
# are all nav). Until 2026-11-25 only `zuixin` was read, so "we crawl gov.cn" meant a
# few policy documents a week and NONE of 要闻 or the press-release column.
#   name            -> stored as classify_main_name (the section label)
#   refetch_bodyless-> zuixin keeps its old behaviour (retry a held row with no body);
#                      the news feeds skip any held URL, so a video-only item is not
#                      re-fetched every night forever.
#   articles_only   -> keep only gov.cn article pages (.../content_<id>.htm). Measured
#                      on a scratch crawl 2026-11-25: 107 of 395 要闻 rows are
#                      tv.cctv.com video links, and 75 of 480 新闻发布 rows are the
#                      index page of a per-briefing mini-site (/xinwen/2026zccfh/<n>/
#                      index.htm, /zhuanti/...). Neither yields a body here, and storing
#                      them would file bodiless cctv.com URLs under site_key 'gov'.
#                      The briefing mini-sites are a real gap (国务院政策例行吹风会
#                      transcripts): see data/known_missing_sections.yaml.
FEEDS = {
    "zuixin": {
        "name": "政策文件",
        "url": JSON_FEED_URL,                       # ~1,100 rows, 2020-
        "refetch_bodyless": True,
    },
    "yaowen": {
        "name": "要闻",
        "url": "https://www.gov.cn/yaowen/liebiao/YAOWENLIEBIAO.json",   # rolling 400 rows, ~4 weeks
        "refetch_bodyless": False,
        "articles_only": True,
    },
    "fabu": {
        "name": "新闻发布",
        "url": "https://www.gov.cn/lianbo/fabu/TONGYONGLIEBIAODRQ.json",  # ~700 rows, 2022-10-
        "refetch_bodyless": False,
        "articles_only": True,
        "briefings": True,      # its 吹风会 / 联防联控 mini-site rows -> crawl_briefing
    },
}

# ---------------------------------------------------------------------------
# Historical archive: the State Council Policy Document Library (政策文件库).
# The rolling JSON feed above only covers recent docs, so old 国发/国办/国函
# documents (cited thousands of times but aged out of the feed) were never
# captured. This paginated search API is the full archive.
#
# API (reverse-engineered from the zcwjk SPA's app.js, 2026-07):
#   https://sousuo.www.gov.cn/search-gov/data?t=<category>&p=<page>&n=<size>&...
# Each category `t` returns searchVO.listVO[] with title / url / pcode (文号) /
# puborg / pubtime, plus searchVO.totalCount + totalpage. The `url` is a normal
# gov.cn content page the body/metadata extractors below already parse, and
# `pcode` gives the 文号 up front (so citations resolve even before body fetch).
# ---------------------------------------------------------------------------
LIBRARY_API = "https://sousuo.www.gov.cn/search-gov/data"
LIBRARY_CATEGORIES = {
    "gw": "zhengcelibrary_gw",   # 国务院公文 — State Council formal docs (~6.2k)
    "bm": "zhengcelibrary_bm",   # 部门文件 — central ministry docs (~12.7k)
    # 中央文件 — 中共中央 / 中办国办 texts (党章, 党内法规, 中发/中办发, 纲要). ~566 docs
    # (2026-10). Added for citation recovery: the A6 queue head found 21/24 probed
    # 中央文件 instruments here by exact title and none in the corpus
    # (docs/working/a6-recoverable-head.md). Same JSON shape as gw/bm; `url` is a
    # normal /zhengce/<yyyymm>/content_N.htm page (#UCAP-CONTENT body).
    "zy": "zhengcelibrary_zy",
}


def _library_page(category_t: str, page: int, n: int = 50) -> dict | None:
    """Fetch one page of the policy-document-library search API."""
    params = {
        "t": category_t, "q": "", "timetype": "timezd", "mintime": "", "maxtime": "",
        "sort": "", "sortType": "1", "searchfield": "", "pcodeJiguan": "", "childtype": "",
        "subchildtype": "", "tsbq": "", "pubtimeyear": "", "pubtimeqarter": "",
        "pcodeYear": "", "pcodeNum": "", "filetype": "", "p": str(page), "n": str(n),
        "inpro": "", "bmfl": "", "dup": "", "orpro": "",
    }
    url = LIBRARY_API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
        "Referer": "https://sousuo.www.gov.cn/zcwjk/policyDocumentLibrary",
        "Accept": "application/json, text/plain, */*",
    })
    for attempt in range(3):
        try:
            raw = urllib.request.urlopen(req, timeout=45).read().decode("utf-8", "replace")
            return json.loads(raw)
        except Exception as e:
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
            else:
                log.warning(f"  library page {page} ({category_t}) failed: {e}")
                return None


def _ms_to_date(ms) -> str:
    """Convert a millisecond epoch (pubtime/ptime) to 'YYYY-MM-DD'."""
    try:
        return datetime.fromtimestamp(int(ms) / 1000).strftime("%Y-%m-%d")
    except (ValueError, TypeError, OSError):
        return ""


def crawl_library(conn, categories=("gw",), n: int = 50, deep: bool = False,
                  limit: int = 0, fetch_bodies: bool = True):
    """Crawl the historical policy-document library (archival backfill).

    Sorted newest-first. `deep=True` walks every page (initial full backfill);
    otherwise it stops after 2 consecutive pages of already-held docs (cheap
    incremental catch-up). `pcode` (文号) is stored as document_number up front,
    so citations resolve even when a body fetch fails.
    """
    store_site(conn, SITE_KEY, SITE_CFG)
    total_stored = 0

    for cat in categories:
        cat_t = LIBRARY_CATEGORIES.get(cat, cat)
        first = _library_page(cat_t, 1, n)
        if not first or "searchVO" not in first:
            log.warning(f"Library [{cat}]: no data, skipping")
            continue
        sv = first["searchVO"]
        total, total_pages = sv.get("totalCount", 0), sv.get("totalpage", 0)
        log.info(f"Library [{cat}={cat_t}]: {total} docs across {total_pages} pages (n={n})")

        consecutive_all_seen = 0
        for p in range(1, total_pages + 1):
            page = first if p == 1 else _library_page(cat_t, p, n)
            items = (page or {}).get("searchVO", {}).get("listVO") or []
            if not items:
                log.info(f"  page {p}: empty — stopping")
                break

            new_on_page = 0
            for it in items:
                url = it.get("url", "")
                if not url:
                    continue
                existing = conn.execute(
                    "SELECT id, body_text_cn FROM documents WHERE url = ? AND url != ''", (url,)
                ).fetchone()
                if existing and existing[1]:
                    continue  # already have body — skip
                new_on_page += 1

                doc_id = existing[0] if existing else next_id(conn)
                pcode = (it.get("pcode") or it.get("wenhao") or it.get("fwzh") or "").strip()
                title = re.sub(r"<[^>]+>", "", it.get("title", "")).strip()
                publisher = it.get("puborg", "")
                date_published = _ms_to_date(it.get("pubtime"))

                body_text, raw_html_path = "", ""
                doc_number = pcode
                if fetch_bodies:
                    try:
                        doc_html = fetch(url)
                        table_info = _extract_metadata_table(doc_html)
                        doc_number = table_info.get("document_number", "") or pcode
                        publisher = table_info.get("publisher", "") or publisher
                        if table_info.get("title"):
                            title = table_info["title"]
                        body_text = _extract_body(doc_html)
                        if doc_html:
                            raw_html_path = save_raw_html(SITE_KEY, doc_id, doc_html)
                    except Exception as e:
                        log.warning(f"  body fetch failed {url}: {e}")
                    time.sleep(REQUEST_DELAY)

                store_document(conn, SITE_KEY, {
                    "id": doc_id,
                    "title": title,
                    "document_number": doc_number,
                    "publisher": publisher,
                    "date_published": date_published,
                    "body_text_cn": body_text,
                    "url": url,
                    "classify_main_name": "政策文件",
                    "raw_html_path": raw_html_path,
                })
                total_stored += 1
                if limit and total_stored >= limit:
                    conn.commit()
                    log.info(f"Library crawl: hit limit {limit} ({total_stored} stored)")
                    return total_stored

            if p % 10 == 0:
                conn.commit()
                log.info(f"  page {p}/{total_pages}: {total_stored} stored")

            # Incremental early-exit (skip during a deep full backfill)
            if not deep:
                if new_on_page == 0:
                    consecutive_all_seen += 1
                    if consecutive_all_seen >= 2:
                        log.info(f"  2 consecutive all-held pages — stopping (incremental)")
                        break
                else:
                    consecutive_all_seen = 0
            time.sleep(REQUEST_DELAY)

        conn.commit()

    log.info(f"=== Library crawl total: {total_stored} documents stored ===")
    return total_stored


def _extract_meta(html: str) -> dict:
    """Extract structured metadata from <meta> tags."""
    meta = {}
    for name in ("manuscriptId", "firstpublishedtime", "lastmodifiedtime",
                 "keywords", "description", "author", "lanmu", "catalog"):
        m = re.search(rf'<meta\s+name=["\']?{name}["\']?\s+content=["\']([^"\']*)["\']', html, re.IGNORECASE)
        if m:
            meta[name] = m.group(1).strip()
    return meta


# Generic header-table label -> field map, in PRIORITY order per field (the first
# alias listed wins when a page carries several, e.g. 发文字号 beats 文号).
# Labels are compared after _norm_label (tags/whitespace/colon stripped), so
# "标　　题", "发文字号：" and "文件编号:" all match.
_META_LABEL_ALIASES = {
    "document_number": ("发文字号", "文件编号", "文号", "发文文号", "文件文号", "字号"),
    "publisher": ("发文机关", "发布机构", "发文单位", "发布单位", "制发机关", "发布部门"),
    "date_written_str": ("成文日期", "发文日期", "印发日期", "签发日期"),  # NOT 生成日期: it is the index-record stamp (梁溪 shows it AFTER 公开日期)
    "date_published_str": ("发布日期", "公开日期", "公布日期"),
    "classify_theme_name": ("主题分类",),
    # NO title alias here: generic tables on dept sites (fj_zjt procurement notices)
    # carry a "名称" cell that would replace the real title; pass 1 still sets title.
    "identifier": ("索引号", "信息索引号", "公开索引号"),
}
_META_LABEL_TO_FIELD = {}
for _f, _als in _META_LABEL_ALIASES.items():
    for _rank, _a in enumerate(_als):
        _META_LABEL_TO_FIELD[_a] = (_f, _rank)

_TAG_RE = re.compile(r"<[^>]+>")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_WS_RE = re.compile(r"[\s\u3000\xa0]+")          # label normalisation: ALL whitespace
# Value whitespace: collapse ASCII/nbsp runs but KEEP \u2002 / \u3000 separators --
# gov.cn separates multi-issuer publishers with it ("财政部\u2002商务部") and the
# stored values carry it. Zero-width chars (\u200b/\ufeff) are stripped outright.
_VALUE_WS_RE = re.compile(r"[ \t\r\n\f\v\xa0]+")  # \u3000 kept too (feed-style separators)
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
# "—  —", "---", "无", "暂无" placeholders the CMS renders in an empty cell
_PLACEHOLDER_RE = re.compile(r"^[\s\u3000\xa0—\-－–―/]*(?:无|暂无|空)?[\s\u3000\xa0—\-－–―/]*$")


def _meta_text(fragment: str) -> str:
    """HTML fragment -> plain text: drop comments/tags, unescape, collapse space."""
    t = _COMMENT_RE.sub("", fragment)
    t = _TAG_RE.sub("", t)
    t = (t.replace("&nbsp;", " ").replace("&#160;", " ").replace("&amp;", "&")
          .replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"'))
    t = _ZERO_WIDTH_RE.sub("", t)
    return _VALUE_WS_RE.sub(" ", t).strip()


def _norm_label(fragment: str) -> str:
    """Label cell -> comparable key: no whitespace, no trailing 全角/半角 colon."""
    t = _meta_text(fragment)
    t = _WS_RE.sub("", t)
    return t.rstrip("：:∶").strip()


def _iter_label_value_pairs(html: str):
    """Yield (label_key, raw_value_fragment) from every header-table dialect.

    Supported layouts:
      (1) <th>/<td> cells walked in order -- a cell whose text is a known label is
          paired with the NEXT cell (so rows holding 2-3 label/value pairs work);
      (2) <dt>LABEL</dt><dd>VALUE</dd>;
      (3) <li>/<p>/<div> with a leading <span|b|strong|label|em>LABEL</...> and the
          value as the rest of the container's text.
    """
    cells = [m.group(2) for m in re.finditer(r"<(t[hd])\b[^>]*>(.*?)</\1\s*>", html, re.DOTALL | re.IGNORECASE)]
    for i in range(len(cells) - 1):
        key = _norm_label(cells[i])
        if key in _META_LABEL_TO_FIELD:
            yield key, cells[i + 1]
    for m in re.finditer(r"<dt\b[^>]*>(.*?)</dt\s*>\s*<dd\b[^>]*>(.*?)</dd\s*>", html, re.DOTALL | re.IGNORECASE):
        key = _norm_label(m.group(1))
        if key in _META_LABEL_TO_FIELD:
            yield key, m.group(2)
    for m in re.finditer(
        r"<(li|p|div)\b[^>]*>\s*<(span|b|strong|label|em|i)\b[^>]*>(.*?)</\2\s*>(.*?)</\1\s*>",
        html, re.DOTALL | re.IGNORECASE,
    ):
        key = _norm_label(m.group(3))
        if key in _META_LABEL_TO_FIELD:
            yield key, m.group(4)


def _extract_metadata_table(html: str) -> dict:
    """Extract structured fields from a document's metadata header table.

    Pass 1 is the original gov.cn Template A parser (<td><b>LABEL：</b></td><td>VALUE</td>)
    and is unchanged, so every site that already produced fields keeps producing the
    SAME values. Pass 2 is the generic label->field walk (_iter_label_value_pairs) and
    only fills keys pass 1 left empty -- it is what reaches the intertid CMS tables
    (无锡 + wxd_* districts: 文件编号 / 发布机构 / 成文日期 / 公开日期 ... with
    <!--<$[WJBH]>--> comment-wrapped values and "—  —" placeholders) and the
    dt/dd and li/span header lists of other CMSes. 公开方式 / 效力状况 etc. are ignored.
    """
    info = {}
    # Match table rows: <td><b>LABEL：</b></td><td>VALUE</td>
    for m in re.finditer(
        r'<td[^>]*><b>([^<]+)：?\s*</b></td>\s*<td[^>]*>(.*?)</td>',
        html, re.DOTALL,
    ):
        label = m.group(1).replace('\u3000', '').strip()
        value = re.sub(r'<[^>]+>', '', m.group(2)).strip()
        if label == '发文字号':
            info['document_number'] = value
        elif label == '发文机关':
            info['publisher'] = value
        elif label == '成文日期':
            info['date_written_str'] = value
        elif label == '发布日期':
            info['date_published_str'] = value
        elif label == '主题分类':
            info['classify_theme_name'] = value
        elif label in ('标题', '标\u3000\u3000题'):
            info['title'] = value
        elif label == '索引号' or '索' in label:
            info['identifier'] = value

    # Generic pass: best-ranked alias per field, never overriding pass-1 values.
    best = {}  # field -> (rank, value)
    for key, raw in _iter_label_value_pairs(html):
        field, rank = _META_LABEL_TO_FIELD[key]
        if info.get(field):
            continue
        value = _meta_text(raw).lstrip("：:∶ ").strip()
        if not value or len(value) > 300 or _PLACEHOLDER_RE.match(value):
            continue
        if field not in best or rank < best[field][0]:
            best[field] = (rank, value)
    for field, (_rank, value) in best.items():
        info[field] = value
    return info


def _extract_title(html: str) -> str:
    """Extract title from h1#ti or <title> tag."""
    # Template B: <h1 id="ti">
    m = re.search(r'<h1[^>]*id=["\']ti["\'][^>]*>(.*?)</h1>', html, re.DOTALL)
    if m:
        return re.sub(r'<[^>]+>', '', m.group(1)).strip()
    # Fallback: <title>
    m = re.search(r'<title>(.*?)</title>', html)
    if m:
        title = m.group(1).strip()
        # Remove suffix like "_水利_中国政府网"
        title = re.sub(r'_[^_]+_中国政府网$', '', title)
        return title
    return ""


def _extract_source(html: str) -> str:
    """Extract source from Template B's div.pages-date > span.font."""
    m = re.search(r'<span\s+class="font[^"]*">来源：([^<]+)</span>', html)
    if m:
        return m.group(1).strip()
    return ""


def _extract_body(html: str) -> str:
    """Extract body text from #UCAP-CONTENT."""
    m = re.search(r'id=["\']UCAP-CONTENT["\'][^>]*>(.*?)</div>\s*(?:</div>|</table>)',
                  html, re.DOTALL)
    if not m:
        return ""
    content = m.group(1)
    # Replace <br> and <p> boundaries with newlines
    content = re.sub(r'<br\s*/?\s*>', '\n', content)
    content = re.sub(r'</p>', '\n', content)
    # Strip HTML tags
    text = re.sub(r'<[^>]+>', '', content)
    # Clean whitespace
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n\s*\n', '\n', text)
    text = text.strip()
    # Unescape HTML entities
    text = text.replace("&nbsp;", " ").replace("&lt;", "<")
    text = text.replace("&gt;", ">").replace("&amp;", "&")
    if len(text) > 20:
        return text
    return ""


_ARTICLE_URL_RE = re.compile(r"^https?://www\.gov\.cn/.*/content_\d+\.html?$")


def fetch_document_list(url: str = JSON_FEED_URL) -> list[dict]:
    """Fetch one JSON feed and return document entries."""
    log.info(f"Fetching document list from {url}")
    data = fetch_json(url)
    log.info(f"  Found {len(data)} documents in JSON feed")
    return data


def crawl_all(conn, fetch_bodies: bool = True, feeds: list[str] | None = None):
    """Crawl every feed in FEEDS (or the named ones). One feed failing does not
    stop the others; a failure is logged and makes the run exit non-zero."""
    store_site(conn, SITE_KEY, SITE_CFG)
    failed = []
    for key in (feeds or list(FEEDS)):
        try:
            crawl_feed(conn, key, FEEDS[key], fetch_bodies=fetch_bodies)
        except Exception as e:
            failed.append(key)
            log.error(f"  feed {key} failed: {e}")
    if failed:
        raise SystemExit(f"gov: feed(s) failed: {', '.join(failed)}")


def crawl_feed(conn, feed_key: str, feed: dict, fetch_bodies: bool = True):
    """Crawl all documents from one JSON feed."""
    section_name = feed["name"]
    refetch_bodyless = feed.get("refetch_bodyless", True)
    log.info(f"--- Feed: {section_name} ({feed_key}) ---")
    entries = fetch_document_list(feed["url"])
    if feed.get("articles_only"):
        kept = [e for e in entries if _ARTICLE_URL_RE.match(e.get("URL", "") or "")]
        briefings = [e for e in entries if briefing_series_of(e.get("URL", ""))]
        log.info(f"  articles_only: kept {len(kept)} of {len(entries)} "
                 f"(dropped external video links and mini-site index pages; "
                 f"{len(briefings)} briefing mini-sites go to the transcript walker)")
        entries = kept
        if feed.get("briefings") and fetch_bodies:
            tally = {}
            for e in briefings:
                o = crawl_briefing(conn, e["URL"], title_hint=e.get("TITLE", ""))
                tally[o] = tally.get(o, 0) + 1
                if o != "held":
                    time.sleep(REQUEST_DELAY)
            log.info(f"  briefing transcripts: {tally}")
    stored = 0
    bodies = 0

    for entry in entries:
        doc_url = entry.get("URL", "")
        title = entry.get("TITLE", "")
        date_published = entry.get("DOCRELPUBTIME", "")

        if not doc_url or not title:
            continue

        # Check if already stored with body text
        existing = conn.execute(
            "SELECT id, body_text_cn FROM documents WHERE url = ? AND url != ''", (doc_url,)
        ).fetchone()
        if existing and (existing[1] or not refetch_bodyless):
            stored += 1
            continue

        doc_id = existing[0] if existing else next_id(conn)

        body_text = ""
        raw_html_path = ""
        doc_number = ""
        publisher = ""
        identifier = ""
        classify_theme = ""
        keywords = ""

        if fetch_bodies:
            try:
                doc_html = fetch(doc_url)

                # Extract from <meta> tags
                meta = _extract_meta(doc_html)
                keywords = meta.get("keywords", "")
                if meta.get("firstpublishedtime"):
                    date_published = meta["firstpublishedtime"].replace("-", "-")

                # Try Template A metadata table
                table_info = _extract_metadata_table(doc_html)
                doc_number = table_info.get("document_number", "")
                publisher = table_info.get("publisher", "")
                identifier = table_info.get("identifier", "")
                classify_theme = table_info.get("classify_theme_name", "")
                if table_info.get("title"):
                    title = table_info["title"]

                # Template B fallback for publisher
                if not publisher:
                    publisher = _extract_source(doc_html)

                # Title fallback
                if not title or len(title) < 5:
                    extracted_title = _extract_title(doc_html)
                    if extracted_title:
                        title = extracted_title

                # Body text
                body_text = _extract_body(doc_html)

                if doc_html:
                    raw_html_path = save_raw_html(SITE_KEY, doc_id, doc_html)
                    bodies += 1
            except Exception as e:
                log.warning(f"  Failed to fetch {doc_url}: {e}")
            time.sleep(REQUEST_DELAY)

        store_document(conn, SITE_KEY, {
            "id": doc_id,
            "title": title,
            "document_number": doc_number,
            "identifier": identifier,
            "publisher": publisher,
            "keywords": keywords,
            "date_published": date_published,
            "body_text_cn": body_text,
            "url": doc_url,
            "classify_theme_name": classify_theme,
            "classify_main_name": section_name,
            "raw_html_path": raw_html_path,
        })
        stored += 1

        if stored % 20 == 0:
            conn.commit()
            log.info(f"  Progress: {stored}/{len(entries)} stored, {bodies} bodies")

    conn.commit()
    log.info(f"=== State Council {section_name}: {stored} documents, {bodies} bodies ===")


# ---------------------------------------------------------------------------
# 国务院政策例行吹风会 (and the 2020-22 联防联控机制 pressers): per-briefing MINI-SITES.
#
# Each briefing is a mini-site /xinwen/<year>zccfh/<n>/index.htm (or
# /xinwen/gwylflkjz<n>/index.htm). The index page is a landing page (photos, links
# to the policy being briefed); the TRANSCRIPT is one link away, and where it lives
# changed three times (measured from the droplet 2026-11-30):
#   2017-2022  /xinwen/<y>zccfh/<n>/wzsl.htm            text in <div class="online_list">
#   2023       /xinwen/<y>zccfh/<n>/wzsl/               same online_list markup
#   2024-      /zccfh/<y>[n]zccfh/<yyyymmdd>/wzsl/...   wzsl/ (online_list) or a
#              .../wzsl/<yyyymm>/content_<id>.htm article (#UCAP-CONTENT)
# Numbering is sequential per year, and 2017-2019 write 1-9 ZERO-PADDED (/09/ answers,
# /9/ is a 404) and START AT 10 (21 in 2017): every lower bare number 404s.
# TRAP: the 2023 index template carries a stale "文字实录" link to ANOTHER briefing
# (/xinwen/2022zccfh/6/wzsl.htm) beside its own ./wzsl/, so "the first 文字实录 link"
# is wrong. A transcript link is accepted only under the briefing's own directory or
# under /zccfh/ (the 2024 layout), and the "全部文字" / "查看全文" anchors win.
# Stored URL = the transcript page; relation = briefing_index=<index url>, which is
# also the held-check, so the nightly and the backfill never fetch a briefing twice.
# ---------------------------------------------------------------------------
BRIEFING_SERIES = {
    "zccfh": {"name": "国务院政策例行吹风会",
              "index": "https://www.gov.cn/xinwen/{year}zccfh/{n}/index.htm"},
    "gwylflkjz": {"name": "国务院联防联控机制新闻发布会",
                  "index": "https://www.gov.cn/xinwen/gwylflkjz{n}/index.htm"},
}
BRIEFING_INDEX_RE = re.compile(
    r"^https?://www\.gov\.cn/xinwen/(?:(\d{4})zccfh/(\d+)|gwylflkjz(\d+))/index\.htm$")
_FULL_TEXT_ANCHORS = ("全部文字", "查看全文")


def briefing_series_of(index_url: str) -> str:
    m = BRIEFING_INDEX_RE.match(index_url or "")
    if not m:
        return ""
    return "gwylflkjz" if m.group(3) else "zccfh"


def extract_briefing_body(html: str) -> str:
    """Transcript text from any of the three templates: #UCAP-CONTENT (2026 article
    pages) first, else <div class="online_list"> (2017-2025 wzsl pages)."""
    body = _extract_body(html)
    if body:
        return body
    text = div_text(html, r"\bonline_list\b")
    return text if len(text) > 200 else ""


def briefing_transcript_url(index_html: str, index_url: str) -> str:
    """The transcript link of one briefing index page, or ''."""
    own_dir = index_url.rsplit("/", 1)[0] + "/"
    best, fallback = "", ""
    for href, text in re.findall(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', index_html, re.S):
        text = re.sub(r"<[^>]+>|\s+", "", text)
        full = any(a in text for a in _FULL_TEXT_ANCHORS)
        if "wzsl" not in href and not full:
            continue
        url = urllib.parse.urljoin(index_url, href)
        if not (url.startswith(own_dir) or "/zccfh/" in url):
            continue        # another briefing's transcript (the 2023 template residue)
        if full:
            return url
        if "实录" in text and not fallback:
            fallback = url
        if not best:
            best = url
    return fallback or best


def briefing_frame_url(page_html: str, page_url: str, index_url: str) -> str:
    """Early-2018 transcript pages (wzsl.htm) are an empty frame around wz.htm in the
    same briefing directory; the site-wide header/footer are iframes too, so only a
    frame inside the briefing's own directory counts."""
    own_dir = index_url.rsplit("/", 1)[0] + "/"
    for src in re.findall(r'<iframe\b[^>]*\bsrc="([^"]+)"', page_html, re.I):
        url = urllib.parse.urljoin(page_url, src)
        if url.startswith(own_dir) and url != page_url:
            return url
    return ""


def briefing_meta(index_html: str, series: str) -> dict:
    """Title + date of one briefing, from its index page."""
    out = {"title": "", "date": ""}
    t = re.search(r"<title>(.*?)</title>", index_html, re.S)
    page_title = re.sub(r"\s+", "", t.group(1)).split("_")[0] if t else ""
    d = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", page_title)
    if d:
        out["date"] = f"{d.group(1)}-{int(d.group(2)):02d}-{int(d.group(3)):02d}"
    else:
        ts = re.search(r"(\d{4}-\d{2}-\d{2}) \d{2}:\d{2}", index_html)
        out["date"] = ts.group(1) if ts else ""
    name = BRIEFING_SERIES[series]["name"]
    plain = re.sub(r"<[^>]+>", "", index_html)
    # 2023-: "...请X介绍Y有关情况，并答记者问。"  2018: "...介绍Y。并答记者问。"
    topic = re.search(r"举行" + name[:6] + r"[^。]{0,200}?介绍([^。]{2,90}?)"
                      r"(有关(?:工作)?情况|[，。]\s*并答记者问|。)", plain)
    if topic:
        tail = topic.group(2) if topic.group(2).startswith("有关") else ""
        out["title"] = f"{name}介绍{topic.group(1)}{tail}"
    else:
        out["title"] = page_title or name
    return out


def _cst_ts(date_str: str) -> int:
    from datetime import timedelta, timezone
    try:
        return int(datetime.strptime(date_str[:10], "%Y-%m-%d")
                   .replace(tzinfo=timezone(timedelta(hours=8))).timestamp())
    except ValueError:
        return 0


def crawl_briefing(conn, index_url: str, title_hint: str = "", fetch_bodies: bool = True) -> str:
    """One briefing mini-site -> one stored transcript row. Returns 'held', 'stored',
    'nobody' (stored without text), 'missing' (index 404) or 'failed'."""
    series = briefing_series_of(index_url) or "zccfh"
    held = conn.execute(
        "SELECT 1 FROM documents WHERE relation = ? AND body_text_cn != ''",
        (f"briefing_index={index_url}",)).fetchone()
    if held:
        return "held"
    try:
        index_html = fetch(index_url)
    except urllib.error.HTTPError as e:
        return "missing" if e.code == 404 else "failed"
    except Exception as e:  # noqa: BLE001
        log.warning(f"  briefing index {index_url}: {e}")
        return "failed"
    meta = briefing_meta(index_html, series)
    title = title_hint or meta["title"]
    turl = briefing_transcript_url(index_html, index_url)
    body, page_html = "", ""
    if turl and fetch_bodies:
        time.sleep(REQUEST_DELAY)
        try:
            page_html = fetch(turl)
            body = extract_briefing_body(page_html)
            frame = briefing_frame_url(page_html, turl, index_url)
            if not body and frame:   # early 2018: wzsl.htm only frames wz.htm
                time.sleep(REQUEST_DELAY)
                page_html, turl = fetch(frame), frame
                body = extract_briefing_body(page_html)
            if not body:   # a wzsl/ list page: follow its own article link
                own = turl if turl.endswith("/") else turl.rsplit("/", 1)[0] + "/"
                for href in re.findall(r'href="([^"]*content_\d+\.html?)"', page_html):
                    u = urllib.parse.urljoin(turl, href)
                    if u.startswith(own):
                        time.sleep(REQUEST_DELAY)
                        page_html = fetch(u)
                        body, turl = extract_briefing_body(page_html), u
                        break
        except Exception as e:  # noqa: BLE001
            log.warning(f"  transcript {turl}: {e}")
    if not body:                       # 2018-style index pages carry the text inline
        inline = extract_briefing_body(index_html)
        if inline:
            body, turl, page_html = inline, index_url, index_html
    url = turl or index_url
    # an earlier bodiless row of this briefing may sit under a different transcript URL
    existing = (conn.execute("SELECT id FROM documents WHERE relation = ? AND site_key = ?",
                             (f"briefing_index={index_url}", SITE_KEY)).fetchone()
                or conn.execute("SELECT id FROM documents WHERE url = ? AND url != ''",
                                (url,)).fetchone())
    doc_id = existing[0] if existing else next_id(conn)
    raw = save_raw_html(SITE_KEY, doc_id, page_html) if page_html else ""
    store_document(conn, SITE_KEY, {
        "id": doc_id, "title": title, "publisher": "国务院新闻办公室",
        "date_published": meta["date"], "date_written": _cst_ts(meta["date"]),
        "body_text_cn": body, "url": url,
        "classify_main_name": BRIEFING_SERIES[series]["name"],
        "relation": f"briefing_index={index_url}", "raw_html_path": raw,
    })
    conn.commit()
    return "stored" if body else "nobody"


def briefing_index_urls(series: str, year: int = 0, max_n: int = 260):
    """(n, candidate index URLs) of one series (one year for zccfh), in order. For
    zccfh 1-9 are tried bare AND zero-padded (2017-2019 pad them)."""
    tmpl = BRIEFING_SERIES[series]["index"]
    for n in range(1, max_n + 1):
        forms = [str(n)] + ([f"{n:02d}"] if n < 10 and series == "zccfh" else [])
        yield n, [tmpl.format(year=year, n=f) for f in forms]


def crawl_briefings(conn, series: str = "zccfh", years=(), max_new: int = 0,
                    fetch_bodies: bool = True, gap: int = 12) -> dict:
    """Walk a series' mini-sites by number (the backfill; the nightly instead routes
    the 新闻发布 feed's own mini-site rows through crawl_briefing). A run of `gap`
    consecutive 404s ends a year, counted only past n=24 (2017-2019 start at 10/21)."""
    store_site(conn, SITE_KEY, SITE_CFG)
    tally = {}
    for year in (years or [0]):
        misses = 0
        for n, urls in briefing_index_urls(series, year):
            outcome = "missing"
            for u in urls:
                outcome = crawl_briefing(conn, u, fetch_bodies=fetch_bodies)
                if outcome != "held":
                    time.sleep(REQUEST_DELAY)
                if outcome != "missing":
                    break
            tally[outcome] = tally.get(outcome, 0) + 1
            misses = misses + 1 if outcome == "missing" else 0
            if misses >= gap and n > 24:
                break
            if max_new and tally.get("stored", 0) + tally.get("nobody", 0) >= max_new:
                break
        log.info(f"  {series} {year or ''}: {tally}")
    return tally


def main():
    parser = argparse.ArgumentParser(description="State Council Policy Crawler")
    parser.add_argument("--stats", action="store_true", help="Show database stats")
    parser.add_argument("--list-only", action="store_true",
                        help="List document URLs without fetching bodies")
    parser.add_argument("--library", action="store_true",
                        help="Crawl the historical policy-document library (archival backfill) "
                             "instead of the rolling 'latest' feed")
    parser.add_argument("--categories", default="gw",
                        help="Comma-separated library categories: gw (国务院公文), bm (部门文件), "
                             "zy (中央文件). Default: gw")
    parser.add_argument("--deep", action="store_true",
                        help="With --library: walk EVERY page (full backfill). Without it, the "
                             "library crawl stops after 2 all-held pages (incremental).")
    parser.add_argument("--limit", type=int, default=0,
                        help="With --library: stop after N stored docs (0 = no cap)")
    parser.add_argument("--feed", action="append", choices=list(FEEDS),
                        help="Crawl only this JSON feed (repeatable). Default: all of FEEDS")
    parser.add_argument("--briefings", choices=list(BRIEFING_SERIES),
                        help="Walk a briefing series' mini-sites by number (backfill): "
                             "zccfh = 国务院政策例行吹风会, gwylflkjz = 联防联控机制发布会")
    parser.add_argument("--years", default="",
                        help="With --briefings zccfh: comma list or range, e.g. 2017-2026")
    parser.add_argument("--max-new", type=int, default=0,
                        help="With --briefings: stop after N new rows")
    parser.add_argument("--db", type=str, help="Path to SQLite database (default: documents.db)")
    args = parser.parse_args()

    conn = init_db(args.db) if args.db else init_db()

    if args.stats:
        show_stats(conn)
        conn.close()
        return

    if args.briefings:
        years = []
        for part in filter(None, args.years.split(",")):
            a, _, b = part.partition("-")
            years += list(range(int(a), int(b or a) + 1))
        if args.briefings == "zccfh" and not years:
            years = [datetime.now().year]
        crawl_briefings(conn, args.briefings, years if args.briefings == "zccfh" else (),
                        max_new=args.max_new, fetch_bodies=not args.list_only)
        conn.close()
        return

    if args.library:
        cats = [c.strip() for c in args.categories.split(",") if c.strip()]
        crawl_library(conn, categories=cats, deep=args.deep, limit=args.limit,
                      fetch_bodies=not args.list_only)
    else:
        crawl_all(conn, fetch_bodies=not args.list_only, feeds=args.feed)
    show_stats(conn)
    conn.close()


if __name__ == "__main__":
    main()
