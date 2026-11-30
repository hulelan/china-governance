#!/usr/bin/env python3
"""Section DISCOVERY: the sections a site's own navigation shows that no crawler declares.

Why (2026-11-30). `section_registry` (scripts/build_section_registry.py) can only describe
what a crawler DECLARES; a column nobody configured is invisible to it, which is how samr
went without its 新闻发布厅 and gov.cn without 要闻 while every site-level number looked
fine. `data/known_missing_sections.yaml` records such gaps, but only after a person has
found them. This job finds the candidates: for each central site and provincial portal it
fetches the homepage (plus one hop into its 政务公开 / 新闻发布 landings), extracts the
navigation and column links, normalizes them to a (host, directory) key and diffs that key
against

  * the sections the crawler declares (`collect()` from build_section_registry),
  * the URL families we already HOLD documents under,
  * the known-missing YAML, and
  * an ignore list for site chrome (登录, 无障碍, English, 网站地图 ...).

Each candidate gets a status: `declared` | `held` | `ignored` | `new`. `new` is the work
list: a column the site shows, no crawler reads, and we hold nothing from.

Writes ONE small table, at the end, in one short transaction (like
build_section_registry --write): `section_discovery(site_key, url, label, first_seen,
last_seen, status, reason, held_docs, admin_level)` + `section_discovery_meta`. Rows are
UPSERTed so `first_seen` survives reruns; a candidate that disappears keeps its old
`last_seen`, so a stale row reads as "seen until". The fetches are byte-checked: CN gov
sites answer 200 with a ~1 KB anti-bot shell, so a homepage under 3 KB or 50 CJK
characters is recorded as a stub and yields nothing, never "no sections".

    python3 scripts/discover_sections.py --dry-run --site mee          # print, write nothing
    python3 scripts/discover_sections.py --write --max-sites 150 --budget 1500
    python3 scripts/discover_sections.py --dry-run --out-db /tmp/disc.db   # table elsewhere

Run ON THE DROPLET (its IP is the vantage). Weekly in daily_sync.sh (run_weekly).
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import build_section_registry as reg  # noqa: E402

DEFAULT_DB = ROOT / "documents.db"
KNOWN_MISSING = ROOT / "data" / "known_missing_sections.yaml"
UA = {"User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")}

CJK = re.compile(r"[一-鿿]")
_A_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.I | re.S)
_HREF_RE = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.I)
_TITLE_RE = re.compile(r"""title\s*=\s*["']([^"']+)["']""", re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

# Site chrome: never a content section. Matched against the WHOLE label (after trimming),
# or as a substring for the multi-character ones that only ever mean chrome.
IGNORE_EXACT = {
    "首页", "返回首页", "网站首页", "登录", "注册", "登录注册", "无障碍", "无障碍浏览", "长者模式",
    "适老化", "老年模式", "关怀版", "English", "ENGLISH", "网站地图", "站点地图", "关于我们",
    "联系我们", "设为首页", "加入收藏", "收藏本站", "繁体", "简体", "繁體", "繁体版", "简体版",
    "手机版", "移动版", "微信", "微博", "RSS", "帮助", "隐私声明", "隐私政策", "版权声明",
    "网站声明", "免责声明", "搜索", "高级搜索", "更多", "更多>>", "更多>", ">>", "下载",
    "打印", "关闭", "分享", "上一页", "下一页", "尾页", "主站", "网站纠错", "我要纠错",
    "政务新媒体", "新媒体矩阵", "智能问答", "在线客服", "退出", "个人中心", "用户中心",
    "繁", "简", "EN", "邮箱", "局长信箱", "部长信箱", "领导信箱", "留言", "我要留言",
    # navigation to services / org pages: never a publication column
    "组织机构", "机构设置", "机构职能", "常用电话", "政务服务", "互动交流", "互动", "办事服务",
    "网上办事", "在线办事", "在线服务", "便民服务", "办事指南", "公共服务",
}
IGNORE_SUBSTR = ("无障碍", "网站地图", "纠错", "登录", "注册", "适老", "长者", "关怀", "繁體",
                 "加入收藏", "设为首页", "网站声明", "隐私", "版权", "ICP", "备案", "公网安备",
                 "举报", "党政机关", "网站标识", "Copyright", "copyright",
                 # online-service platforms and apps, not publication columns
                 "邮箱", "信箱", "平台", "系统", "客户端", "APP", "App", "小程序", "公众号")
IGNORE_PATH = re.compile(r"(/search|/login|/user/|/register|/english/|/en/|/sitemap|/wza|"
                         r"/rss|/accessibility|/old/|/ft/|/big5|/i18n)", re.I)
# An ARTICLE, not a column: t-date, /art/YYYY/, content_N, date directories, files.
ARTICLE_PATH = re.compile(
    r"(/t\d{8}_\d+|/art/\d{4}/|content_\d+|/c_\d{6,}|/\d{6,8}/|/20\d\d-\d\d/|/20\d\d/\d\d/|"
    r"/20\d\d/\d{4}/|/c\d{6,}/|/content\.s?html?$|/\d{4}-\d\d-\d\d/|\$\{|"
    r"post_\d+|art_\d+_\d+|/detail|/[0-9a-f]{24,}|\.(pdf|docx?|xlsx?|zip|rar|jpe?g|png|gif|mp4|wps)$)",
    re.I)
# Landings worth ONE hop: their own column lists are what the homepage menu hides.
HOP_RE = re.compile(r"(政务公开|信息公开|政府信息公开|新闻发布|新闻中心|政策|公开)")
# Ranking of a `new` candidate for the work list: instrument / enforcement / release words
# up, media and service words down. A ranking, never a filter: every candidate is stored.
_SCORE_UP = re.compile(r"(公告|通知|政策|文件|法规|规章|规范性|解读|发布会|新闻发布|发布|通报|处罚|"
                       r"执法|决定|批复|答复|提案|建议|征求意见|意见|公示|报告|规划|标准|统计|数据)")
_SCORE_MID = re.compile(r"(动态|要闻|新闻|信息|公开|工作)")
_SCORE_DOWN = re.compile(r"(视频|图片|图解|直播|专题|访谈|服务|查询|办事|下载|互动|在线|学习|党建)")


def score(label: str) -> int:
    """3 per instrument/enforcement word (max one), 1 for news-ish, -2 for media/service."""
    sc = 3 if _SCORE_UP.search(label) else (1 if _SCORE_MID.search(label) else 0)
    return sc - (2 if _SCORE_DOWN.search(label) else 0)


MAX_DEPTH = 4          # path segments; deeper links are almost always articles or leaves
MAX_PER_SITE = 250


def zone_of(host: str) -> str:
    labels = (host or "").lower().split(".")
    if len(labels) >= 3 and labels[-2] in ("gov", "edu", "org", "com", "net") and labels[-1] == "cn":
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def norm_host(host: str) -> str:
    host = (host or "").lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def clean_label(raw: str) -> str:
    return _WS_RE.sub(" ", unescape(_TAG_RE.sub(" ", raw or ""))).strip(" 　\xa0|·•>»")


def is_chrome(label: str, path: str = "") -> bool:
    if not label or label in IGNORE_EXACT:
        return True
    if any(s in label for s in IGNORE_SUBSTR):
        return True
    return bool(path and IGNORE_PATH.search(path))


def normalize(href: str, page_url: str, site_zone: str) -> tuple[str, str, str] | None:
    """One nav href -> (url, host_key, dir_prefix), or None when it is not a candidate
    column on this site: off-zone, a script/mail link, an article, a file, too deep.

    The key is the DIRECTORY (index.html / list.shtml stripped, via the registry's own
    `norm_prefix`), host without 'www.', scheme ignored — the same shape the registry
    matches documents with, so 'declared' and 'held' compare like with like.
    """
    href = (href or "").strip()
    if not href or href.startswith(("javascript:", "mailto:", "tel:", "#", "data:")):
        return None
    url = urljoin(page_url, href).split("#", 1)[0]
    sp = urlsplit(url)
    if sp.scheme not in ("http", "https") or not sp.netloc:
        return None
    host = sp.netloc.lower()
    if zone_of(host) != site_zone:
        return None
    path = sp.path or "/"
    if ARTICLE_PATH.search(path):
        return None
    _h, pre = reg.norm_prefix(path)
    if pre == "/":
        return None
    if len([p for p in pre.split("/") if p]) > MAX_DEPTH:
        return None
    return f"{sp.scheme}://{host}{path}", norm_host(host), pre


def extract_links(html: str, page_url: str, site_zone: str) -> list[dict]:
    """Every candidate column link on one page, deduplicated by (host, dir)."""
    out, seen = [], set()
    for attrs, inner in _A_RE.findall(html or ""):
        m = _HREF_RE.search(attrs)
        if not m:
            continue
        label = clean_label(inner)
        if not CJK.search(label):
            t = _TITLE_RE.search(attrs)
            label = clean_label(t.group(1)) if t else label
        if not label:
            continue                        # an image / icon link names nothing
        n = normalize(m.group(1), page_url, site_zone)
        if not n:
            continue
        url, hk, pre = n
        if not CJK.search(label) and not is_chrome(label):
            continue                        # an English/icon-only link is not a column name
        if len(label) > 16:
            continue                        # a headline, not a nav label
        key = (hk, pre)
        if key in seen:
            continue
        seen.add(key)
        out.append({"url": url, "host": hk, "prefix": pre, "label": label,
                    "chrome": is_chrome(label, pre)})
        if len(out) >= MAX_PER_SITE:
            break
    return out


# --------------------------------------------------------------------------- #
# the diff
# --------------------------------------------------------------------------- #

def declared_index(site: dict) -> list[tuple[str, str, str]]:
    """[(host_key or '', prefix, section name)] the crawler declares."""
    out = []
    base_host = norm_host(urlsplit(site.get("base_url") or "").netloc)
    for sec in site.get("sections", []):
        for h, pre in sec.get("prefixes", []):
            out.append((norm_host(h) or base_host, pre, sec["name"]))
    return out


def known_missing_index(path: Path = KNOWN_MISSING) -> dict[str, list[tuple[str, str, str]]]:
    import yaml
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except OSError:
        return {}
    out = defaultdict(list)
    for e in raw.get("sections", []) or []:
        if not isinstance(e, dict) or not e.get("site_key"):
            continue
        for p in (e.get("path"), e.get("example_url")):
            # a path field may list several ("/a/ , /b/") or carry a placeholder ("<司局>")
            for p in str(p or "").replace(",", " ").split():
                if "<" in p or "{" in p:
                    continue
                _add_known(out, str(e["site_key"]), p, str(e.get("status", "")))
    return out


def _add_known(out, sk: str, p: str, status: str) -> None:
    if p.startswith("http"):
        sp = urlsplit(p)
        _h, pre = reg.norm_prefix(sp.path or "/")
        out[sk].append((norm_host(sp.netloc), pre, status))
    elif p.startswith("/"):
        _h, pre = reg.norm_prefix(p)
        out[sk].append(("", pre, status))


def _overlaps(a: str, b: str) -> bool:
    """Directory prefixes refer to the same column when one contains the other."""
    return a.startswith(b) or b.startswith(a)


def classify(cand: dict, declared: list, held: dict, known: list) -> tuple[str, str, int]:
    """-> (status, reason, held_docs). Precedence: chrome > declared > known-missing >
    held > new. 'declared' matches either direction of containment, because a crawler may
    declare a landing ('/zwgk/') whose leaves the nav lists, or a leaf the nav shows only
    as its landing. 'held' requires the candidate's own directory to contain held docs."""
    hk, pre = cand["host"], cand["prefix"]
    if cand.get("chrome"):
        return "ignored", "chrome", 0
    for h, p, name in declared:
        if (not h or h == hk) and p != "/" and _overlaps(pre, p):
            return "declared", f"declared: {name}"[:120], 0
    for h, p, st in known:
        if (not h or h == hk) and p != "/" and _overlaps(pre, p):
            return "ignored", f"known_missing: {st}", 0
    n = held.get((hk, pre), 0)
    if n:
        return "held", f"{n} docs held under this directory", n
    return "new", "", 0


def held_families(conn: sqlite3.Connection, site_keys: set[str]) -> dict[str, dict]:
    """{site_key: {(host_key, dir_prefix): n}} for every ancestor directory (depth 1..4) of
    every held URL on those sites. `url` is read from its covering index and joined to the
    header-only site scan by id, exactly like the registry (never in a table scan)."""
    ids = {}
    for i, sk in conn.execute("SELECT id, site_key FROM documents"):
        if sk in site_keys:
            ids[i] = sk
    out: dict[str, dict] = defaultdict(lambda: defaultdict(int))
    for i, url in conn.execute(reg.URL_SQL):
        sk = ids.get(i)
        if not sk:
            continue
        sp = urlsplit(url)
        hk = norm_host(sp.netloc)
        parts = [p for p in (sp.path or "/").split("/") if p][:-1]
        for d in range(1, min(len(parts), MAX_DEPTH) + 1):
            out[sk][(hk, "/" + "/".join(parts[:d]) + "/")] += 1
    return out


# --------------------------------------------------------------------------- #
# fetching
# --------------------------------------------------------------------------- #

def fetch_page(url: str, timeout: int = 20) -> tuple[str, str]:
    """(html, error). Byte-checked by the caller."""
    from crawlers.base import fetch
    try:
        return fetch(url, timeout=timeout, retries=1, headers=UA) or "", ""
    except Exception as e:  # noqa: BLE001
        return "", f"{type(e).__name__}: {e}"[:160]


def is_stub(html: str) -> bool:
    return len(html.encode("utf-8", "ignore")) < 3000 or len(CJK.findall(html)) < 50


def discover_site(site: dict, hops: int = 3, fetcher=fetch_page, delay: float = 1.0) -> dict:
    """Homepage + up to `hops` landing pages -> {'candidates': [...], 'pages': [...]}."""
    base = (site.get("base_url") or "").rstrip("/") + "/"
    zone = zone_of(urlsplit(base).netloc)
    pages, cands, seen = [], [], set()

    def take(url):
        html, err = fetcher(url)
        stub = bool(html) and is_stub(html)
        pages.append({"url": url, "bytes": len(html.encode("utf-8", "ignore")),
                      "cjk": len(CJK.findall(html)), "err": err, "stub": stub})
        if err or stub:
            return []
        new = []
        for c in extract_links(html, url, zone):
            k = (c["host"], c["prefix"])
            if k not in seen:
                seen.add(k)
                cands.append(c)
                new.append(c)
        return new

    first = take(base)
    hop_to = [c for c in first if not c["chrome"] and HOP_RE.search(c["label"])][:hops]
    for c in hop_to:
        time.sleep(delay)
        take(c["url"])
    return {"candidates": cands, "pages": pages}


def target_sites(sites: dict, only: str | None = None) -> list[dict]:
    """Central sites and provincial PORTALS (not the dept tier, which is group='dept')."""
    out = []
    for sk, s in sorted(sites.items()):
        if sk.startswith("__") or not s.get("base_url"):
            continue
        if only:
            if sk == only:
                out.append(s)
            continue
        lvl = s.get("admin_level")
        if lvl == "central" or (lvl == "provincial" and s.get("group") not in ("dept",)):
            out.append(s)
    return out


# --------------------------------------------------------------------------- #
# the table
# --------------------------------------------------------------------------- #

SCHEMA = """
CREATE TABLE IF NOT EXISTS section_discovery (
    site_key TEXT NOT NULL, url TEXT NOT NULL, label TEXT,
    host TEXT, prefix TEXT, admin_level TEXT,
    first_seen TEXT, last_seen TEXT,
    status TEXT,          -- new | declared | held | ignored
    reason TEXT, held_docs INTEGER,
    score INTEGER,        -- work-list rank of a `new` row (see score())
    PRIMARY KEY (site_key, host, prefix)
);
CREATE INDEX IF NOT EXISTS idx_section_discovery_status ON section_discovery(status, site_key);
CREATE TABLE IF NOT EXISTS section_discovery_meta (k TEXT PRIMARY KEY, v TEXT);
"""
COLUMNS = ["site_key", "url", "label", "host", "prefix", "admin_level", "first_seen",
           "last_seen", "status", "reason", "held_docs", "score"]


def write_table(db_path: Path, rows: list[dict], meta: dict) -> None:
    """UPSERT in ONE short transaction; first_seen is kept from an earlier run."""
    conn = sqlite3.connect(str(db_path), timeout=60)
    conn.execute("PRAGMA busy_timeout=60000")
    try:
        conn.executescript(SCHEMA)
        with conn:
            conn.executemany(
                f"INSERT INTO section_discovery ({', '.join(COLUMNS)}) "
                f"VALUES ({', '.join('?' for _ in COLUMNS)}) "
                "ON CONFLICT(site_key, host, prefix) DO UPDATE SET "
                "url=excluded.url, label=excluded.label, admin_level=excluded.admin_level, "
                "last_seen=excluded.last_seen, status=excluded.status, reason=excluded.reason, "
                "held_docs=excluded.held_docs, score=excluded.score",
                [tuple(r.get(c) for c in COLUMNS) for r in rows])
            conn.executemany("INSERT OR REPLACE INTO section_discovery_meta (k, v) VALUES (?, ?)",
                             [(k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
                              for k, v in meta.items()])
    finally:
        conn.close()


def run(sites: list[dict], held: dict, known: dict, today: str, budget: float, workers: int,
        hops: int, fetcher=fetch_page, delay: float = 1.0) -> tuple[list[dict], dict]:
    t0 = time.time()
    rows, per_site = [], {}
    lock = threading.Lock()

    def one(s):
        if time.time() - t0 > budget:
            with lock:
                per_site[s["site_key"]] = {"skipped": "budget"}
            return
        res = discover_site(s, hops=hops, fetcher=fetcher, delay=delay)
        dec = declared_index(s)
        h = held.get(s["site_key"], {})
        kn = known.get(s["site_key"], [])
        out = []
        for c in res["candidates"]:
            st, why, n = classify(c, dec, h, kn)
            out.append({"site_key": s["site_key"], "url": c["url"], "label": c["label"],
                        "host": c["host"], "prefix": c["prefix"],
                        "admin_level": s.get("admin_level", ""), "first_seen": today,
                        "last_seen": today, "status": st, "reason": why, "held_docs": n,
                        "score": score(c["label"])})
        with lock:
            rows.extend(out)
            per_site[s["site_key"]] = {
                "pages": res["pages"],
                "counts": {k: sum(1 for r in out if r["status"] == k)
                           for k in ("new", "declared", "held", "ignored")}}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        list(ex.map(one, sites))
    meta = {
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "sites": str(len(sites)),
        "sites_probed": str(sum(1 for v in per_site.values() if "pages" in v)),
        "sites_stub_or_error": str(sum(1 for v in per_site.values() if "pages" in v and v["pages"]
                                       and (v["pages"][0]["err"] or v["pages"][0]["stub"]))),
        "candidates": str(len(rows)),
        "new": str(sum(1 for r in rows if r["status"] == "new")),
        "seconds": f"{time.time() - t0:.0f}",
        "per_site": per_site,
    }
    return rows, meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", default=str(DEFAULT_DB), help="read held URLs from (read-only)")
    ap.add_argument("--write", action="store_true", help="upsert section_discovery into --db")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out-db", help="write the table into THIS sqlite file instead (a preview)")
    ap.add_argument("--site", help="one site only")
    ap.add_argument("--max-sites", type=int, default=0, help="cap on sites probed (0 = all)")
    ap.add_argument("--budget", type=float, default=1500, help="seconds; sites not started by "
                                                               "then are skipped")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--hops", type=int, default=3, help="landing pages followed per site")
    ap.add_argument("--today", help="YYYY-MM-DD override (tests)")
    ap.add_argument("--show", type=int, default=40, help="print this many 'new' rows")
    args = ap.parse_args(argv)
    if not (args.write or args.dry_run):
        ap.error("pass --write or --dry-run")

    sites = reg.collect()
    sites.pop("__import_errors__", None)
    targets = target_sites(sites, args.site)
    if args.max_sites:
        targets = targets[:args.max_sites]
    ro = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True, timeout=60)
    ro.execute("PRAGMA busy_timeout=60000")
    try:
        held = held_families(ro, {s["site_key"] for s in targets})
    finally:
        ro.close()
    known = known_missing_index()
    today = args.today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rows, meta = run(targets, held, known, today, args.budget, args.workers, args.hops)

    if args.out_db:
        write_table(Path(args.out_db), rows, meta)
    if args.write:
        write_table(Path(args.db), rows, meta)
    new = sorted((r for r in rows if r["status"] == "new"), key=lambda r: (-r["score"], r["site_key"], r["prefix"]))
    for r in new[:args.show]:
        print(f"  NEW {r['site_key']:12} {r['label'][:16]:16} {r['url']}")
    print(f"section discovery: {meta['sites_probed']}/{meta['sites']} sites probed, "
          f"{meta['sites_stub_or_error']} stub/error homepages, {meta['candidates']} candidates, "
          f"{meta['new']} new ({'written' if args.write else 'dry run'}, {meta['seconds']}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
