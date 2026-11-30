"""
国家税务总局 (State Taxation Administration) crawler — the 政策法规库 (fgk).

fgk.chinatax.gov.cn is a heavily-defended JS app; this crawler decodes its three
layers:

 1. **C3VK cookie challenge** — every dynamic URL first returns a ~380 B JS shell
    that sets `document.cookie = "C3VK=<token>; path=/; max-age=300"` and reloads.
    Re-requesting with that cookie yields the real page. The cookie is domain-wide
    for 5 min, so `_Session` solves once and reuses it (re-solving only when a
    shell reappears) — halving requests over a ~10k-doc crawl.
 2. **layui shell** — the category list page (`/zcfgk/cNNN/listflfg.html`) renders
    its rows client-side; the useful bit is a `channelId = <32-hex UUID>` var (the
    URL's `cNNN` is a decoy).
 3. **JSON list API** — `POST https://www.chinatax.gov.cn/getFileListByCodeId`
    with `{codeId:'', channelId:<uuid>, page, size}` returns
    `results.data.results[]` (title, url, publishedTimeStr) + `total`.

Article bodies live on the fgk subdomain (the API's `url` points at www, which
404s) in a `class="article"` container.

Categories are the `listflfg*` list pages (法律/行政法规/部门规章/规范性文件/
税收政策), ~9,900 docs total. The API returns newest-first, so incremental runs
early-exit a category once a full page is all-held.

Usage:
    python -m crawlers.chinatax                 # all categories, incremental
    python -m crawlers.chinatax --max-docs 500  # bounded backfill chunk
    python -m crawlers.chinatax --list-only     # metadata only, skip bodies
    python -m crawlers.chinatax --news sabg --max-pages 58 --db X.db   # 税案通报, whole column

Since 2026-11-30 the bare run also walks the www news columns in NEWS_CHANNELS
(税案通报, 新闻发布会) to NEWS_NIGHTLY_PAGES; see the block above crawl_news.
"""
import argparse
import html as H
import json
import re
import ssl
import time
import urllib.parse
import urllib.request

from crawlers.base import (
    fetch, init_db, log, next_id, save_raw_html,
    show_stats, store_document, store_site,
)

SITE_KEY = "chinatax"
CFG = {"name": "State Taxation Administration (国家税务总局)",
       "base_url": "https://fgk.chinatax.gov.cn", "admin_level": "central"}
FGK = "https://fgk.chinatax.gov.cn"
API = "https://www.chinatax.gov.cn/getFileListByCodeId"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE
try:
    _CTX.set_ciphers("DEFAULT@SECLEVEL=1")
except ssl.SSLError:
    pass

# Document categories (list pages carrying a channelId + a getFileListByCodeId feed).
CATEGORY_PATHS = [
    "/zcfgk/c100006/listflfg.html",     # 税收法规规章 (~5000)
    "/zcfgk/c102416/listflfg.html",     # (~1500)
    "/zcfgk/c100012/listflfg.html",     # (~1900)
    "/zcfgk/c102424/listflfg.html",     # (~800)
    "/zcfgk/c100013/listflfg.html",     # 其他文件 (~480)
    "/zcfgk/c100009/listflfg_fg.html",  # 行政法规 (~75)
    "/zcfgk/c100010/listflfg_fg.html",  # (~65)
    "/zcfgk/c102440/listflfg.html",     # (~35)
]

_C3VK_RE = re.compile(r"C3VK=([a-z0-9]+)")
_CHANNEL_RE = re.compile(r"channelId\s*=\s*[\"']?([a-f0-9]{32})")

# List page size. The API serves up to 500/page fast; 200 keeps each response
# modest while cutting a 5000-doc category from 167 list-calls to 25 — fewer
# round trips = less chance of the fgk server throttling our IP (which is what
# stalled the earlier deep-offset backfill: concurrent clients, not a real cap).
PAGE_SIZE = 200
_DOCNUM_RE = re.compile(r"([一-鿿]{2,12}〔\d{4}〕\d+号|国税发〔\d{4}〕\d+号|财税〔\d{4}〕\d+号)")


class _Session:
    """Fetches through the C3VK challenge, caching the domain-wide cookie.

    The cookie is max-age=300; we refresh it proactively (every 240 s) so body
    fetches don't each pay a re-challenge round trip once it expires, and the API
    (which doesn't return a shell) doesn't silently fail on an expired cookie.
    """

    def __init__(self):
        self.cookie = ""
        self.cookie_at = 0.0

    def _fresh(self):
        return self.cookie and (time.time() - self.cookie_at) < 240

    def get(self, url, tries=3):
        body = ""
        for _ in range(tries):
            hdr = {"User-Agent": UA, "Referer": FGK + "/"}
            if self.cookie:
                hdr["Cookie"] = self.cookie
            body = fetch(url, headers=hdr)
            m = _C3VK_RE.search(body)
            if m and len(body) < 1500:          # a challenge shell, not real content
                self.cookie = "C3VK=" + m.group(1)
                self.cookie_at = time.time()
                continue
            return body
        return body

    def ensure_cookie(self):
        if not self._fresh():
            self.get(FGK + "/")               # re-solves + stamps cookie_at

    def api(self, channel_id, page, size=30):
        self.ensure_cookie()
        data = urllib.parse.urlencode(
            {"codeId": "", "channelId": channel_id, "page": page, "size": size}).encode()
        hdr = {"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded",
               "Referer": FGK + "/", "Origin": FGK}
        if self.cookie:
            hdr["Cookie"] = self.cookie
        req = urllib.request.Request(API, data=data, headers=hdr, method="POST")
        raw = urllib.request.urlopen(req, timeout=25, context=_CTX).read()
        return json.loads(raw)["results"]["data"]


def _fgk_url(api_url):
    # API returns a www.chinatax.gov.cn URL (404s); the article lives on fgk.
    return re.sub(r"^https?://[^/]+", FGK, api_url)


def _body_of(html):
    i = html.find('class="article')
    if i < 0:
        i = html.find('class="content')
    region = html[i:i + 80_000] if i >= 0 else html
    region = re.split(r'(相关(?:附件|链接|文件)|class="[^"]*(?:foot|share|xglj))', region, 1)[0]
    ps = [H.unescape(re.sub(r"<[^>]+>", "", p)).strip()
          for p in re.findall(r"<p[^>]*>(.*?)</p>", region, re.S)]
    return "\n".join(p for p in ps if len(p) >= 8)


def crawl(conn, fetch_bodies=True, max_docs=None, full=False):
    store_site(conn, SITE_KEY, CFG)
    sess = _Session()
    stored = 0
    for path in CATEGORY_PATHS:
        if max_docs and stored >= max_docs:
            break
        lp = sess.get(FGK + path)
        cm = _CHANNEL_RE.search(lp)
        if not cm:
            log.warning(f"[{SITE_KEY}] no channelId for {path}")
            continue
        channel = cm.group(1)
        try:
            first = sess.api(channel, 1, 1)
        except Exception as e:
            log.warning(f"[{SITE_KEY}] api {path}: {e}")
            continue
        total = first.get("total", 0)
        log.info(f"[{SITE_KEY}] {path} channel={channel[:10]} total={total}")
        page, done = 1, False
        while not done:
            try:
                d = sess.api(channel, page, PAGE_SIZE)
            except Exception as e:
                log.warning(f"  api page {page}: {e}")
                break
            rows = d.get("results", [])
            if not rows:
                break
            all_held = True
            for it in rows:
                url = _fgk_url(it.get("url", ""))
                if not url or "content" not in url:
                    continue
                if conn.execute("SELECT 1 FROM documents WHERE url=? AND url != ''", (url,)).fetchone():
                    continue
                all_held = False
                title = H.unescape(it.get("title", "")).strip()
                date_pub = (it.get("publishedTimeStr", "") or "")[:10]
                doc_id = next_id(conn)
                body, raw, nm = "", "", None
                if fetch_bodies:
                    try:
                        art = sess.get(url)
                        body = _body_of(art)
                        nm = _DOCNUM_RE.search(body[:400]) or _DOCNUM_RE.search(title)
                        raw = save_raw_html(SITE_KEY, doc_id, art)
                    except Exception as e:
                        log.warning(f"  body {url}: {e}")
                    time.sleep(0.3)
                store_document(conn, SITE_KEY, {
                    "id": doc_id, "title": title,
                    "document_number": nm.group(1) if nm else "",
                    "date_published": date_pub,
                    "body_text_cn": body, "url": url,
                    "classify_main_name": it.get("channelName", "税收政策"),
                    "raw_html_path": raw, "admin_level": "central",
                })
                stored += 1
                if max_docs and stored >= max_docs:
                    done = True
                    break
            conn.commit()
            # Incremental: a full page all-held means we've reached known docs.
            # --full disables this so a resumed backfill pages through the gap
            # (skip-held dedups already-crawled docs) instead of stopping early.
            if not full and all_held and len(rows) == PAGE_SIZE:
                break
            page += 1
            if page > (total // PAGE_SIZE + 2):
                break
    log.info(f"[{SITE_KEY}] done: {stored} new docs")
    return stored


# --- www.chinatax.gov.cn news columns (added 2026-11-30, section triage) -------------
# Not the fgk library: plain server-rendered lists at /chinatax/manuscriptList/<code>,
# 20 rows a page, "共N页" in the pager, newest first. Articles are
# /chinatax/n810219/.../c<id>/content.html on www (no C3VK challenge from the droplet).
# The lists print http:// URLs while the column landing prints relative ones, so
# the URL is normalized to https before the held check.
#   c102025  税案通报  ~58 pages (~1,160 cases: 虚开 / 骗税 / 偷逃税 enforcement notices)
#   n1865308 新闻发布会 transcripts (bodies 9-13k chars)
# Named *_CHANNELS so scripts/build_section_registry.py reads it as a section container.
NEWS_CHANNELS = {
    "sabg": ("c102025", "税案通报"),
    "xwfbh": ("n1865308", "新闻发布会"),
}
NEWS_NIGHTLY_PAGES = 2
WWW = "https://www.chinatax.gov.cn"
_NEWS_ROW_RE = re.compile(
    r'<a\s+href="((?:https?://www\.chinatax\.gov\.cn)?/chinatax/[^"]*/c\d+/content\.html)"[^>]*>'
    r'(.*?)</a>\s*<span[^>]*>\s*\[?\s*(\d{4}-\d{2}-\d{2})', re.S)
_NEWS_PAGES_RE = re.compile(r"共\s*(\d+)\s*页")


def _news_list_url(code, label, page):
    q = urllib.parse.urlencode({"_isAgg": 0, "_pageSize": 20, "_template": "index",
                                "_channelName": label, "page": page})
    return f"{WWW}/chinatax/manuscriptList/{code}?{q}"


def _parse_news_list(html):
    """-> ([{url, title, date}], total_pages). Pure; pinned in tests."""
    rows, seen = [], set()
    for m in _NEWS_ROW_RE.finditer(html):
        path = re.sub(r"^https?://www\.chinatax\.gov\.cn", "", m.group(1))
        url = WWW + path
        if url in seen:
            continue
        seen.add(url)
        rows.append({"url": url, "title": H.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip(),
                     "date": m.group(3)})
    pm = _NEWS_PAGES_RE.search(html)
    return rows, int(pm.group(1)) if pm else 1


def crawl_news(conn, key, max_pages=NEWS_NIGHTLY_PAGES, fetch_bodies=True):
    """Walk one www news column; stop after a page with no new rows."""
    from crawlers.govcms import _extract_body   # the probe's extractor (2-13k chars measured)
    code, label = NEWS_CHANNELS[key]
    store_site(conn, SITE_KEY, CFG)
    # www answers the C3VK challenge shell too once a run gets going: the first backfill
    # with a plain fetch() stored 20 rows of which 17 were shells (no body) and then
    # parsed page 2 to 0 rows. _Session solves and reuses the cookie.
    sess = _Session()
    stored, page, total = 0, 1, 1
    while page <= min(max_pages, total):
        try:
            rows, total = _parse_news_list(sess.get(_news_list_url(code, label, page)))
        except Exception as e:
            log.warning(f"[{SITE_KEY}:{key}] page {page}: {e}")
            break
        if not rows:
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
                    art = sess.get(r["url"])
                    if _C3VK_RE.search(art) and len(art) < 1500:
                        log.warning(f"  challenge shell persisted for {r['url']}; not stored")
                        continue
                    body = _extract_body(art)
                    nm = _DOCNUM_RE.search(body[:400])
                    raw = save_raw_html(SITE_KEY, doc_id, art)
                except Exception as e:
                    log.warning(f"  body {r['url']}: {e}")
                time.sleep(0.5)
            store_document(conn, SITE_KEY, {
                "id": doc_id, "title": r["title"],
                "document_number": nm.group(1) if nm else "",
                "date_published": r["date"], "body_text_cn": body, "url": r["url"],
                "classify_main_name": label, "raw_html_path": raw, "admin_level": "central",
            })
            stored += 1
        conn.commit()
        log.info(f"[{SITE_KEY}:{key}] page {page}/{total}: {len(rows)} rows, {new} new")
        if new == 0:
            break
        page += 1
    log.info(f"[{SITE_KEY}:{key}] done: {stored} new docs")
    return stored


def main():
    ap = argparse.ArgumentParser(description="国家税务总局 (STA) 政策法规库 crawler")
    ap.add_argument("--news", choices=list(NEWS_CHANNELS),
                    help="one www news column only (税案通报 sabg / 新闻发布会 xwfbh); skips fgk")
    ap.add_argument("--max-pages", type=int, default=NEWS_NIGHTLY_PAGES,
                    help=f"news-column pages to walk (default {NEWS_NIGHTLY_PAGES}; sabg has ~58)")
    ap.add_argument("--list-only", action="store_true", help="metadata only, skip bodies")
    ap.add_argument("--max-docs", type=int, help="cap docs this run (bounded backfill)")
    ap.add_argument("--full", action="store_true", help="page every category fully (resumable backfill; no early-exit)")
    ap.add_argument("--db")
    args = ap.parse_args()
    conn = init_db(args.db) if args.db else init_db()
    if args.news:
        crawl_news(conn, args.news, args.max_pages, fetch_bodies=not args.list_only)
    else:
        crawl(conn, fetch_bodies=not args.list_only, max_docs=args.max_docs, full=args.full)
        for key in NEWS_CHANNELS:
            crawl_news(conn, key, args.max_pages, fetch_bodies=not args.list_only)
    show_stats(conn)


if __name__ == "__main__":
    main()
