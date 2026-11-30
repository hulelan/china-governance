"""
中国证券监督管理委员会 (China Securities Regulatory Commission) crawler.

Crawls the 政策法规库 (zcfgk) — CSRC rules, regulations, and policy notices.
The zcfgk index is a hub linking ~150 article pages as
`/csrc/c{node}/c{node}/content.shtml` (node IDs, no date in the URL), so we
extract per-article: title from `<title>` (minus the "_中国证券监督管理委员会"
suffix), date from a 发布日期/成文日期 label (falling back to the first date on
the page), 文号 where present, and body from the `class="content"` region.

Columns (added 2026-11-30, docs/working/section-triage-2026-11.md): 稽查执法 (c100200,
~340 enforcement notices, 18 per page) and 新闻发布会 (c100029, ~330 transcripts). They are `common_list.shtml` / `common_list_N.shtml` pages with a
`<span class="date">` per row, and their articles use a DIFFERENT template from the
zcfgk pages: the body is `<div class="detail-news">` and the header says `日期：`,
not `发布日期`, so `_body_of` (anchored on 发布日期) read the page chrome and the
section probe returned 4 characters. `_column_body_of` reads the detail-news div.

Usage:
    python -m crawlers.csrc                         # zcfgk + every column, nightly depth
    python -m crawlers.csrc --list-only
    python -m crawlers.csrc --section jczf --max-pages 19 --db X.db   # whole 稽查执法 column
"""
import argparse
import html as H
import re
import time

from crawlers.base import (
    REQUEST_DELAY, fetch, init_db, log, next_id, save_raw_html,
    show_stats, store_document, store_site,
)

SITE_KEY = "csrc"
CFG = {"name": "China Securities Regulatory Commission (证监会)",
       "base_url": "http://www.csrc.gov.cn", "admin_level": "central"}
INDEX_URLS = [
    "http://www.csrc.gov.cn/csrc/xxgk/zcfgk/index.shtml",
]
# key -> (column id, label). Column pages are fetched over https: the http host only
# 301s there, and the http hop timed out from Python on the droplet (2026-11-30).
SECTIONS = {
    "jczf": ("c100200", "稽查执法"),
    "xwfbh": ("c100029", "新闻发布会"),   # newest row 2024-04-12: a closed series, walked once
}
# NOT added: 证监会要闻 c100028/common_list.shtml (12 pages) stops at 2021-12-10; the live
# 要闻 on /csrc/xwfb/ loads from common_xq_list by script, and 23 of 24 of its rows are held.
NIGHTLY_PAGES = 2
_COL_ROW_RE = re.compile(
    r'<a\s+href="(/csrc/c\d+/c[0-9a-z]+/content\.shtml)"[^>]*>(.*?)</a>\s*'
    r'<span class="date">\s*(\d{4}-\d{2}-\d{2})', re.S)
_PAGER_RE = re.compile(r"createPageHTML\('page_div',\s*(\d+),")
_DETAIL_RE = re.compile(r'<div class="detail-news">(.*?)(?:<div\s+id="files"|$)', re.S)
# CSRC throttles bursts: after a rapid backfill it serves the section index
# (~208 KB, bare "证监会" <title>) instead of the article. We use browser headers +
# a polite delay; throttled responses resolve to a _SKIP_TITLES title, so they are
# skipped (never stored as garbage) rather than corrupting the row.
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
_HEADERS = {"User-Agent": _UA, "Referer": INDEX_URLS[0]}
_DELAY = 2.0

_LINK_RE = re.compile(r"(/csrc/c\d+/c\d+/content\.shtml)")
_TITLE_RE = re.compile(r"<title>([^<]+)</title>")
_TITLE_SUFFIX = re.compile(r"[_|]\s*中国证券监督管理委员会.*$")
_DATE_LABEL = re.compile(r"(?:发布日期|成文日期|发文日期)[^0-9]{0,8}(\d{4}-\d{2}-\d{2})")
_DATE_ANY = re.compile(r"(\d{4}-\d{2}-\d{2})")
_DOCNUM_RE = re.compile(r"(证监[^〔]{0,8}〔\d{4}〕\d+号|[一-鿿]{2,10}〔\d{4}〕\d+号|证监会令第\d+号)")
# Body sits between the article header and the 相关附件/相关链接 block; cut there.
_FOOT_RE = re.compile(r"相关(?:附件|链接|稿件|信息|报道)")
_NOISE_RE = re.compile(r"(版权所有|京ICP|主办[：:]|网站标识|联系我们|证监会介绍|扫一扫|分享到|打印本页)")
# Non-document hub/nav pages that appear among the zcfgk links.
_SKIP_TITLES = ("证监会介绍", "联系我们", "网站地图", "更多", "中国证券监督管理委员会", "机构职能")


def _abs(path):
    return path if path.startswith("http") else "http://www.csrc.gov.cn" + path


def _title_of(html):
    m = _TITLE_RE.search(html)
    return _TITLE_SUFFIX.sub("", H.unescape(m.group(1)).strip()) if m else ""


def _body_of(html):
    # Anchor the body just after the publish-date header; cut at the 相关* footer block.
    dm = _DATE_LABEL.search(html)
    start = dm.end() if dm else 0
    fm = _FOOT_RE.search(html, start)
    region = html[start:fm.start() if fm else start + 60_000]
    ps = [H.unescape(re.sub(r"<[^>]+>", "", p)).strip()
          for p in re.findall(r"<p[^>]*>(.*?)</p>", region, re.S)]
    ps = [p for p in ps if len(p) >= 10 and not _NOISE_RE.search(p)]
    return "\n".join(ps)


def _column_url(col, page):
    """Page 1 is common_list.shtml, page N is common_list_N.shtml."""
    tail = "common_list.shtml" if page <= 1 else f"common_list_{page}.shtml"
    return f"https://www.csrc.gov.cn/csrc/{col}/{tail}"


def _parse_column(html):
    """-> ([{url, title, date}], total_pages). Pure; pinned in tests."""
    rows = [{"url": "https://www.csrc.gov.cn" + m.group(1),
             "title": H.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip(),
             "date": m.group(3)} for m in _COL_ROW_RE.finditer(html)]
    pm = _PAGER_RE.search(html)
    return rows, int(pm.group(1)) if pm else 1


def _column_body_of(html):
    """Body of a column article: the detail-news div, <br> and </p> as line breaks."""
    m = _DETAIL_RE.search(html)
    if not m:
        return _body_of(html)
    region = m.group(1)[:200_000]
    t = re.sub(r"<br\s*/?>|</p>", "\n", region)
    t = H.unescape(re.sub(r"<[^>]+>", "", t)).replace(" ", " ").replace("\xa0", " ")
    return "\n".join(ln.strip() for ln in t.split("\n") if ln.strip())


def crawl_section(conn, key, max_pages=NIGHTLY_PAGES, fetch_bodies=True):
    """Walk one column newest-first; stop after a page with no new rows."""
    col, label = SECTIONS[key]
    store_site(conn, SITE_KEY, CFG)
    stored, page, total = 0, 1, 1
    while page <= min(max_pages, total):
        try:
            rows, total = _parse_column(fetch(_column_url(col, page), headers=_HEADERS))
        except Exception as e:
            log.warning(f"[{SITE_KEY}:{key}] page {page}: {e}")
            break
        if not rows:
            # an empty parse is a template change, not "fully held" (CLAUDE.md trap 2)
            log.warning(f"[{SITE_KEY}:{key}] page {page} parsed to 0 rows")
            break
        new = 0
        for r in rows:
            if conn.execute("SELECT 1 FROM documents WHERE url IN (?, ?) AND url != ''",
                            (r["url"], r["url"].replace("https://", "http://"))).fetchone():
                continue
            new += 1
            doc_id = next_id(conn)
            body, raw, nm = "", "", None
            if fetch_bodies:
                try:
                    art = fetch(r["url"], headers=_HEADERS)
                except Exception as e:
                    log.warning(f"  article {r['url']}: {e}")
                    continue
                if _title_of(art) in _SKIP_TITLES:   # throttled: the index is served instead
                    log.warning(f"  throttled on {r['url']}; skipping")
                    continue
                body = _column_body_of(art)
                nm = _DOCNUM_RE.search(body)
                raw = save_raw_html(SITE_KEY, doc_id, art)
                time.sleep(_DELAY)
            store_document(conn, SITE_KEY, {
                "id": doc_id, "title": r["title"],
                "document_number": nm.group(1) if nm else "",
                "date_published": r["date"], "body_text_cn": body, "url": r["url"],
                "classify_main_name": label, "raw_html_path": raw,
                "admin_level": "central",
            })
            stored += 1
        conn.commit()
        log.info(f"[{SITE_KEY}:{key}] page {page}/{total}: {len(rows)} rows, {new} new")
        if new == 0:
            break
        page += 1
    log.info(f"[{SITE_KEY}:{key}] done: {stored} new docs")
    return stored


def crawl(conn, fetch_bodies=True):
    store_site(conn, SITE_KEY, CFG)
    seen, stored = set(), 0
    for idx_url in INDEX_URLS:
        try:
            idx = fetch(idx_url, headers=_HEADERS)
        except Exception as e:
            log.warning(f"index {idx_url}: {e}")
            continue
        links = sorted({_abs(p) for p in _LINK_RE.findall(idx)})
        log.info(f"[{SITE_KEY}] {len(links)} article links")
        for url in links:
            if url in seen:
                continue
            seen.add(url)
            if conn.execute("SELECT 1 FROM documents WHERE url=? AND url != ''", (url,)).fetchone():
                continue
            doc_id = next_id(conn)
            try:
                art = fetch(url, headers=_HEADERS)
            except Exception as e:
                log.warning(f"  article {url}: {e}")
                continue
            title = _title_of(art)
            if not title or title in _SKIP_TITLES:
                continue
            dm = _DATE_LABEL.search(art) or _DATE_ANY.search(art)
            nm = _DOCNUM_RE.search(art)
            body, raw = "", ""
            if fetch_bodies:
                body = _body_of(art)
                raw = save_raw_html(SITE_KEY, doc_id, art)
            store_document(conn, SITE_KEY, {
                "id": doc_id, "title": title,
                "document_number": nm.group(1) if nm else "",
                "date_published": dm.group(1) if dm else "",
                "body_text_cn": body, "url": url,
                "classify_main_name": "政策法规", "raw_html_path": raw,
                "admin_level": "central",
            })
            stored += 1
            time.sleep(_DELAY)
        conn.commit()
    log.info(f"[{SITE_KEY}] done: {stored} new docs")
    return stored


def main():
    ap = argparse.ArgumentParser(description="中国证监会 (CSRC) crawler")
    ap.add_argument("--list-only", action="store_true")
    ap.add_argument("--section", choices=list(SECTIONS), help="one column only (skips zcfgk)")
    ap.add_argument("--max-pages", type=int, default=NIGHTLY_PAGES,
                    help=f"column pages to walk (default {NIGHTLY_PAGES}; 稽查执法 has 19)")
    ap.add_argument("--db")
    args = ap.parse_args()
    conn = init_db(args.db) if args.db else init_db()
    if args.section:
        crawl_section(conn, args.section, args.max_pages, fetch_bodies=not args.list_only)
    else:
        crawl(conn, fetch_bodies=not args.list_only)
        for key in SECTIONS:
            crawl_section(conn, key, args.max_pages, fetch_bodies=not args.list_only)
    show_stats(conn)


if __name__ == "__main__":
    main()
