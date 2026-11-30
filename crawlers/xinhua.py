"""
Xinhua News Agency (新华社/新华网) crawler.

Crawls articles from www.news.cn via their public JSON datasource API.
Each section page has a Vue.js "superEdit4" frontend that loads article
metadata from static JSON files.  The JSON feeds return up to 1000 articles
with title, date, keywords, author, and source — but no body text.
Body text is fetched from individual article pages (HTML).

Sections:
    general       — 首页综合 (homepage scrape; no archive, so it runs first)
    politics      — 时政 channel   } paginated channel datasources added
    finance(_top) — 财经 channel   } 2026-11-25; ~1,000 items each, so the
    info          — 信息化 channel } first run is a backfill: use
    legal         — 法治 channel   } --max-new 0 --db <separate file>
    tech          — 科技 (technology, AI, digital economy)
    fortune       — 财经 (finance/economy)
    politics_docs — 中央文件发布 (central government documents)
    politics_read — 中央文件解读 (central document analysis/interpretation)

Usage:
    python -m crawlers.xinhua                        # Crawl all sections
    python -m crawlers.xinhua --section tech         # Tech section only
    python -m crawlers.xinhua --section fortune      # Economy section only
    python -m crawlers.xinhua --stats                # Show database stats
    python -m crawlers.xinhua --list-only            # List article URLs
    python -m crawlers.xinhua --db alt.db            # Alternate database
    python -m crawlers.xinhua --max-new 0            # No per-section cap (default 200)
"""

import argparse
import re
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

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

SITE_KEY = "xinhua"
SITE_CFG = {
    "name": "Xinhua News Agency (新华社/新华网)",
    "base_url": "https://www.news.cn",
    "admin_level": "media",
}

CST = timezone(timedelta(hours=8))
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Each section maps to either a JSON datasource endpoint OR a homepage URL.
#
# JSON datasource sections (most of them) use Xinhua's superEdit4 frontend
# which loads articles from `https://www.news.cn/{path_prefix}/ds_{ds_id}.json`.
# These return a structured list of articles with metadata.
#
# The "general" section uses a different mechanism: it scrapes the
# xinhuanet.com homepage HTML for top-level article URLs of the form
# `/{YYYYMMDD}/{uuid}/c.html` (no section prefix). These are the
# domestic/world/政时 stories that the homepage curates and that none of
# the JSON datasources cover. We pull them by direct HTML scraping
# because there's no JSON feed for the homepage stream.
#
# CHANNEL DATASOURCES (2026-11-25). Until then /politics/, /finance/, /info/ and
# /legal/ items reached the corpus only when the homepage scrape happened to
# catch them, and a homepage has no archive (CLAUDE.md Open Question
# 2026-11-05: 0 of 6 brief URLs held, a missing 五中全会公报 in /politics/). Each
# channel page declares its lists as `data="datasource:<id>"`; the ids below are
# the MAIN list of each channel, chosen by sizing every datasource on the page
# and keeping the one whose items are mostly that channel's own path. Each holds up to 1,000
# items, i.e. months of archive, not a day:
#     politics  a6d6…  1,000 items back to 2026-05-29 (~5.5/day, 98% /politics/)
#     finance   d6a9…  1,000 items back to 2024-03    + 3c67… the 50 newest
#     info      ecad…  1,000 items back to 2024-06
#     legal     09a5…  1,000 items back to 2025-09
#     local     5c59…  1,000 items back to 2025-10-14 (~4/day, 94% /local/)   [2026-11-30]
#     comments  8e0f…  1,000 items back to 2025-07-30 (~3.8/day, 100% /comments/: 新华网评)
# NOT added, measured the same day: /world/ (main list 8d52…, ~15/day of foreign news,
# 2026-09-23 onward; not Chinese governance and the volume would triple the tier) and
# /money/ (a173…/725e…, ~3/day, a mix of 金融 news and bank/insurer advertorials such as
# 中华财险…理赔服务纪实; the financial press is already the finmedia tiers' job).
# So the first run is a ~4,000-document backfill. MAX_NEW_PER_SECTION bounds a
# nightly run; `--max-new 0` lifts it for the one-time backfill (run that with
# --db into a separate file). `general` is listed FIRST for the same reason:
# it is the one surface with no archive, so it must never be the section a
# timeout cuts off.
MAX_NEW_PER_SECTION = 200

SECTIONS = {
    "general": {
        "name": "首页综合 (Homepage General News)",
        "discovery_type": "homepage",
        "homepage_url": "https://www.xinhuanet.com/",
    },
    "tech": {
        "name": "科技 (Technology)",
        "path_prefix": "tech",
        "datasource_id": "fd79514d92f34849bc8baef7ce3d5aae",
    },
    "fortune": {
        "name": "财经 (Economy/Finance)",
        "path_prefix": "fortune",
        "datasource_id": "b53aac3e4e6342f699a9e2acdd0ee8fd",
    },
    "politics_docs": {
        "name": "中央文件发布 (Central Documents)",
        "path_prefix": "politics/zywj",
        "datasource_id": "fa4d1c1ddde34b3eb63719d67879d727",
    },
    "politics_read": {
        "name": "中央文件解读 (Document Analysis)",
        "path_prefix": "politics/zywj",
        "datasource_id": "751e4d15841642e5b6b636377247b397",
    },
    "politics": {
        "name": "时政 (Politics channel)",
        "path_prefix": "politics",
        "datasource_id": "a6d618872de143bdafa2556915a7ae12",
    },
    "finance": {
        "name": "财经频道 (Finance channel, main list)",
        "path_prefix": "finance",
        "datasource_id": "d6a989536f4e4dd9a476ca59013a8492",
    },
    "finance_top": {
        "name": "财经频道 (Finance channel, newest 50)",
        "path_prefix": "finance",
        "datasource_id": "3c674891ced54785ae4f7431204fc5ba",
    },
    "info": {
        "name": "信息化 (Info channel)",
        "path_prefix": "info",
        "datasource_id": "ecad31336b7843e8b8057a4f607db36a",
    },
    "legal": {
        "name": "法治 (Legal channel)",
        "path_prefix": "legal",
        "datasource_id": "09a5e1e961ce4763bdb58e87a80363c5",
    },
    # Added 2026-11-30 (see the sizing table above).
    "local": {
        "name": "地方 (Local channel)",
        "path_prefix": "local",
        "datasource_id": "5c5939c2f07b4d9c96de44dad32eadc8",
    },
    "comments": {
        "name": "评论 (Commentary: 新华网评 / 新华时评)",
        "path_prefix": "comments",
        "datasource_id": "8e0f870f8f8b4643a239608debe7f2ee",
    },
}

# Pattern matching general-news article URLs:
#   /{YYYYMMDD}/{32-char hex uuid}/c.html
GENERAL_ARTICLE_PATH_RE = re.compile(r"/(\d{8})/([a-f0-9]{32})/c\.html")


def _parse_date(date_str: str) -> int:
    """Convert 'YYYY-MM-DD HH:MM:SS' to Unix timestamp (midnight CST)."""
    if not date_str:
        return 0
    try:
        dt = datetime.strptime(date_str.strip()[:10], "%Y-%m-%d").replace(tzinfo=CST)
        return int(dt.timestamp())
    except ValueError:
        return 0


def _build_full_url(publish_url: str) -> str:
    """Convert a publishUrl (relative or absolute) to a full URL."""
    publish_url = publish_url.strip()
    if publish_url.startswith("http"):
        return publish_url
    if publish_url.startswith("/"):
        return f"https://www.news.cn{publish_url}"
    return ""


def _discover_from_homepage(section_key: str) -> list[dict]:
    """Scrape xinhuanet.com homepage for general-news article URLs.

    The homepage HTML contains ~150 article links of the form
    `/{YYYYMMDD}/{uuid}/c.html` interspersed with image carousels and
    section widgets. Most are link-only (no inline title) — we pull
    those titles from the article page itself when fetching the body.
    """
    sec = SECTIONS[section_key]
    log.info(f"  Fetching homepage: {sec['homepage_url']}")
    try:
        html = fetch(sec["homepage_url"], headers={"User-Agent": BROWSER_UA})
    except Exception as e:
        log.error(f"  Failed to fetch homepage for {section_key}: {e}")
        return []

    # Collect unique general-news URL paths
    paths = set()
    for m in GENERAL_ARTICLE_PATH_RE.finditer(html):
        paths.add(f"/{m.group(1)}/{m.group(2)}/c.html")

    # Optional: also extract titles from inline anchors so the article
    # fetcher can use them as a fallback if the article page itself is
    # missing a title.
    title_map = {}
    anchor_re = re.compile(
        r'<a[^>]*href="(?:https?://[^/"]+)?(/\d{8}/[a-f0-9]{32}/c\.html)"[^>]*>([^<]{2,200})</a>'
    )
    for m in anchor_re.finditer(html):
        path, text = m.group(1), m.group(2).strip()
        if path not in title_map and text:
            title_map[path] = text

    # Build articles list in the same shape as _fetch_listing
    articles = []
    for path in sorted(paths):
        date_str = ""
        m = re.match(r"/(\d{4})(\d{2})(\d{2})/", path)
        if m:
            date_str = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        articles.append({
            # Canonicalize to www.news.cn (xinhuanet.com aliases to it).
            "url": f"https://www.news.cn{path}",
            "title": title_map.get(path, ""),
            "publish_time": date_str,
            "section": section_key,
            "keywords": "",
            "author": "",
            "source": "",
            "summary": "",
            "content_id": "",
        })
    return articles


def _fetch_listing(section_key: str) -> list[dict]:
    """Fetch the JSON datasource for a section and return article metadata.

    For sections with `discovery_type=homepage`, scrape HTML instead.
    """
    sec = SECTIONS[section_key]
    if sec.get("discovery_type") == "homepage":
        return _discover_from_homepage(section_key)

    json_url = (
        f"https://www.news.cn/{sec['path_prefix']}/"
        f"ds_{sec['datasource_id']}.json"
    )
    log.info(f"  Fetching listing: {json_url}")

    try:
        data = fetch_json(json_url, headers={"User-Agent": BROWSER_UA})
    except Exception as e:
        log.error(f"  Failed to fetch listing for {section_key}: {e}")
        return []

    raw_items = data.get("datasource", [])
    articles = []

    for item in raw_items:
        title = item.get("title", "") or item.get("showTitle", "")
        # Skip items where the title is HTML (link-wrapped) — these are
        # from an older datasource format and lack clean metadata.
        if "<" in title:
            title = re.sub(r"<[^>]+>", "", title).strip()
            if not title:
                continue

        publish_url = item.get("publishUrl", "")
        full_url = _build_full_url(publish_url)
        if not full_url:
            continue
        # Accept both new-style /c.html and old-style /c_NNNNN.htm URLs
        if "/c.html" not in full_url and "/c_" not in full_url:
            continue

        articles.append({
            "url": full_url,
            "title": title,
            "publish_time": item.get("publishTime", ""),
            "keywords": item.get("keywords", ""),
            "author": item.get("author", ""),
            "source": item.get("sourceText", ""),
            "summary": item.get("summary", ""),
            "content_id": item.get("contentId", ""),
            "section": section_key,
        })

    return articles


def _extract_body(html: str) -> str:
    """Extract body text from a Xinhua article page.

    The article body is inside <span id="detailContent"> or
    <div id="detail">.
    """
    # Primary: <span id="detailContent">...</span> (new-style /c.html pages)
    start = html.find('id="detailContent"')
    if start == -1:
        # Fallback: <div id="detail"> (new-style variant)
        start = html.find('id="detail"')
    if start == -1:
        # Fallback: <div class="content clearfix"> (old-style .htm pages)
        start = html.find('class="content clearfix"')
    if start == -1:
        return ""

    # Find the opening tag's closing >
    gt = html.find(">", start)
    if gt == -1:
        return ""

    content_start = gt + 1

    # Find end: look for common markers that follow the article body
    end_pos = len(html)
    for marker in [
        '</span><!--',            # end of detailContent
        '<div class="editor',     # editor attribution
        '<div id="sdgc"',         # related articles sidebar
        '<div class="mfooter',    # mobile footer
        '<div class="pageShare',  # share bar below article
        '<!--责任编辑',             # editor comment
        '<div class="main-right', # right sidebar
        '<div class="columBox',   # old-style related articles
        '<div class="share',      # old-style share bar
        '<div id="fllow',         # old-style follow section
    ]:
        pos = html.find(marker, content_start)
        if pos != -1 and pos < end_pos:
            end_pos = pos

    content = html[content_start:end_pos]

    # Strip HTML to plain text
    content = re.sub(r"<br\s*/?\s*>", "\n", content)
    content = re.sub(r"<p[^>]*>", "\n", content)
    content = re.sub(r"</p>", "", content)
    content = re.sub(r"<div[^>]*>", "\n", content)
    content = re.sub(r"</div>", "", content)
    content = re.sub(r"<img[^>]*>", "", content)
    content = re.sub(r"<style[^>]*>.*?</style>", "", content, flags=re.DOTALL)
    content = re.sub(r"<script[^>]*>.*?</script>", "", content, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", "", content)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n", "\n", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("\u3000", " ")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
        .replace("&quot;", '"')
        .strip()
    )
    # Strip trailing editorial boilerplate
    for cutoff in ["【纠错】", "【责任编辑", "阅读下一篇"]:
        idx = text.find(cutoff)
        if idx > 0:
            text = text[:idx].strip()
    return text if len(text) > 30 else ""


def _extract_meta_from_html(html: str) -> dict:
    """Extract title, date, source from article page HTML as fallback."""
    meta = {}

    # Title: <span class="title">...</span>
    m = re.search(r'<span class="title">([^<]+)</span>', html)
    if m:
        meta["title"] = m.group(1).strip()

    # Title fallback: <title> tag
    if "title" not in meta:
        m = re.search(r"<title>([^<]+)</title>", html)
        if m:
            title = m.group(1).strip()
            # Xinhua titles often end with "_新华网" — strip that
            title = re.sub(r"[_\-]新华网$", "", title).strip()
            if title:
                meta["title"] = title

    # Date: from header-time div — <span class="year"><em>2026</em></span>
    #        <span class="day"><em>03</em>/<em>25</em></span>
    #        <span class="time">09:38:30</span>
    m_year = re.search(r'class="year"[^>]*><em>(\d{4})</em>', html)
    m_day = re.search(r'class="day"[^>]*><em>(\d{2})</em>/<em>(\d{2})</em>', html)
    m_time = re.search(r'class="time"[^>]*>(\d{2}:\d{2}:\d{2})', html)
    if m_year and m_day:
        date_str = f"{m_year.group(1)}-{m_day.group(1)}-{m_day.group(2)}"
        if m_time:
            date_str += f" {m_time.group(1)}"
        meta["date_published"] = date_str

    # Date fallback: mobile header "2026-03-25 09:38:30"
    if "date_published" not in meta:
        m = re.search(r'class="info"[^>]*>\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})', html)
        if m:
            meta["date_published"] = m.group(1).strip()

    # Source: <div class="source">来源：经济日报</div>
    m = re.search(r'class="source"[^>]*>来源[：:]\s*([^<]+)', html)
    if m:
        meta["source"] = m.group(1).strip()

    return meta


def section_cap(max_new) -> int:
    """New documents allowed per section: None -> the nightly default, 0 -> no cap.

    An EXPLICIT value always wins over the default, because the default guards
    the nightly and not the operator (the crawlers.pbc `--max-pages` lesson).
    """
    return MAX_NEW_PER_SECTION if max_new is None else max_new


def crawl(conn, sections: list[str] = None, list_only: bool = False,
          max_new: int = None):
    """Crawl Xinhua articles from the specified sections."""
    cap = section_cap(max_new)
    store_site(conn, SITE_KEY, SITE_CFG)

    if sections is None:
        sections = list(SECTIONS.keys())

    total_stored = 0
    total_skipped = 0

    for section_key in sections:
        if section_key not in SECTIONS:
            log.warning(f"Unknown section: {section_key}")
            continue

        sec = SECTIONS[section_key]
        log.info(f"=== Section: {sec['name']} ({section_key}) ===")

        articles = _fetch_listing(section_key)
        log.info(f"  Found {len(articles)} articles in listing")

        if list_only:
            for a in articles:
                print(f"  [{a['publish_time'][:10]}] {a['title'][:60]}  {a['url']}")
            continue

        stored = 0
        skipped = 0

        for i, article in enumerate(articles):
            if cap and stored >= cap:
                log.info(f"  reached --max-new {cap} for {section_key}; "
                         f"{len(articles) - i} listed items left for the next run")
                break
            url = article["url"]

            # Skip if already crawled with body text
            existing = conn.execute(
                "SELECT id, body_text_cn FROM documents WHERE url = ? AND url != ''", (url,)
            ).fetchone()
            if existing and existing[1]:
                skipped += 1
                continue

            # Fetch article page for body text
            try:
                article_html = fetch(url, headers={"User-Agent": BROWSER_UA})
            except Exception as e:
                log.warning(f"  Failed to fetch {url}: {e}")
                continue

            body_text = _extract_body(article_html)
            html_meta = _extract_meta_from_html(article_html)

            # Use JSON metadata as primary, HTML as fallback
            title = article["title"] or html_meta.get("title", "")
            if not title:
                log.warning(f"  No title for {url}, skipping")
                continue

            date_str = article["publish_time"][:10] or html_meta.get("date_published", "")[:10]
            source = article["source"] or html_meta.get("source", "新华网")

            doc_id = existing[0] if existing else next_id(conn)
            raw_html_path = save_raw_html(SITE_KEY, doc_id, article_html)

            store_document(conn, SITE_KEY, {
                "id": doc_id,
                "title": title,
                "publisher": source,
                "keywords": article.get("keywords", ""),
                "abstract": article.get("summary", ""),
                "date_written": _parse_date(date_str),
                "date_published": date_str,
                "body_text_cn": body_text,
                "url": url,
                "classify_main_name": "媒体报道",
                "raw_html_path": raw_html_path,
            })
            stored += 1

            if stored % 20 == 0:
                conn.commit()
                log.info(
                    f"  Progress: {stored} stored, {skipped} skipped "
                    f"({i+1}/{len(articles)})"
                )

            time.sleep(REQUEST_DELAY)

        conn.commit()
        log.info(
            f"  {sec['name']}: {stored} new, {skipped} skipped, "
            f"{len(articles)} in listing"
        )
        total_stored += stored
        total_skipped += skipped

    log.info(
        f"=== Xinhua total: {total_stored} new, {total_skipped} skipped ==="
    )
    return total_stored


def main():
    parser = argparse.ArgumentParser(description="Xinhua News Agency Crawler")
    parser.add_argument("--stats", action="store_true", help="Show database stats")
    parser.add_argument(
        "--list-only", action="store_true",
        help="List article URLs without fetching body text",
    )
    parser.add_argument(
        "--section", type=str,
        help=f"Crawl a specific section: {', '.join(SECTIONS.keys())}",
    )
    parser.add_argument(
        "--max-new", type=int, default=None,
        help=f"New documents per section (default {MAX_NEW_PER_SECTION}; 0 = no cap, "
             "for the one-time channel backfill into a separate --db)",
    )
    parser.add_argument(
        "--db", type=str,
        help="Path to SQLite database (default: documents.db)",
    )
    args = parser.parse_args()

    conn = init_db(Path(args.db) if args.db else None)

    if args.stats:
        show_stats(conn)
        conn.close()
        return

    sections = [args.section] if args.section else None
    crawl(conn, sections=sections, list_only=args.list_only, max_new=args.max_new)
    show_stats(conn)
    conn.close()


if __name__ == "__main__":
    main()
