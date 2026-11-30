#!/usr/bin/env python3
"""Press-release / press-conference audit of the sites we crawl, at any level.

For every site a crawler declares (the list is read from the crawler code by
`scripts/build_section_registry.collect`, not typed here) this fetches the homepage
FROM WHERE IT RUNS, finds navigation links whose text names a press section
(新闻发布会 / 发布厅 / 发言人 / 吹风会 / 答记者问 / 权威发布 / 新闻稿 ...), fetches each
candidate and byte-checks it: how many bytes, how many CJK characters, how many
article-looking links. HTTP 200 alone is not evidence on CN government hosts (200 + a
160-byte redirect stub or a ~1 KB anti-bot shell are both common), so the verdict
comes from the bytes.

It then asks the read-only corpus whether we hold anything under that section's
path, and whether the crawler config mentions the path.

Generalized 2026-11-30 from the central-only pass (press-conference-coverage.md) to
every level (press-sections-all-sites.md):

  * `--level` picks the admin levels (default `central`, the original behaviour);
    `--tier` narrows to the audit tiers below, `--workers` parallelizes across sites.
  * ONE HOP: a homepage that names no press section is not "clean". The column usually
    sits one level down, under 新闻中心 / 政务公开 / 新闻发布 landings, so up to
    `--hops` such landings are fetched and searched too (`found_via` says where).
  * `--probe` runs `probe_section.probe` on each candidate: the govcms lister's row
    count, how many of those rows we hold, and body lengths of the newest few, which
    is the evidence a section needs before it goes into a crawler.
  * Generic news columns (工作动态 / 政务动态 / 部门动态 / 图片新闻 / 要闻) are NOT press
    sections for this audit; their first two are recorded in `other_news` with an
    article-link count, as a rough volume, so the decision not to add them is visible.
  * Zones known to time out from the droplet (`*.cq.gov.cn` since 2026-09) are not
    fetched at all unless `--no-skip-zones`; their rows say `blocked (zone ...)`.

Run it ON THE DROPLET (its NYC IP is the crawl vantage); it writes nothing but the
CSV named by --out (rows are appended as each site finishes, so a long run that is
cut off keeps what it measured).

    python3 scripts/rnd/discovery/press_section_audit.py --out /tmp/press.csv
    python3 scripts/rnd/discovery/press_section_audit.py --site samr --site mofcom --out /tmp/p.csv
    python3 scripts/rnd/discovery/press_section_audit.py --dump-nav nea   # every nav link
    python3 scripts/rnd/discovery/press_section_audit.py --level provincial,municipal,district,department \\
        --probe --workers 8 --out /tmp/press_all.csv
"""
from __future__ import annotations

import argparse
import csv
import re
import sqlite3
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from crawlers.base import fetch  # noqa: E402
import build_section_registry as reg  # noqa: E402

UA = {"User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")}
PRESS_RE = re.compile(r"新闻发布会|发布会|发布厅|发言人|吹风会|答记者问|记者会|例行记者|新闻发布|"
                      r"权威发布|新闻稿|新闻办")
# Anchor texts that contain 发布 but are not press sections.
NOT_PRESS_RE = re.compile(r"政策发布|文件发布|信息发布|数据发布|标准发布|公告发布|发布时间|发布日期|发布机构|"
                          r"招聘|采购|预警|天气|气象|价格|统计发布|服务发布|项目发布")
# Generic news columns: reported, not added.
NEWS_RE = re.compile(r"工作动态|政务动态|部门动态|图片新闻|要闻|领导活动|区县动态|基层动态|市县动态|"
                     r"新闻动态|新闻中心|政务资讯|今日")
# One-hop landings: where a press column usually sits when the homepage does not name it.
LANDING_RE = re.compile(r"^(新闻中心|新闻资讯|新闻动态|新闻|资讯中心|政务资讯|资讯|要闻动态|"
                        r"政务公开|信息公开|政府信息公开|新闻发布|发布|互动交流|政民互动|走进.{1,4}|"
                        r"网站地图|站点地图|网站导航)$")
# A "更多>" link carries no label; its PATH can still name a press column (武汉's only link to
# /zwgk/xwfbh/ on the homepage is "查看更多>").
MORE_RE = re.compile(r"^(查看)?更多|^more", re.I)
PRESS_PATH_RE = re.compile(r"/(?:xwfbh?|xwfbt|xwfyr|fbh|qwfb|szfxwfbh?|xwfbzt)[/_.]", re.I)
# A sitemap lists every column with its label, so it is searched before the other landings.
SITEMAP_RE = re.compile(r"地图|导航")
A_RE = re.compile(r'<a\b[^>]*?href\s*=\s*["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.S | re.I)
TAG_RE = re.compile(r"<[^>]+>")
CJK_RE = re.compile(r"[一-鿿]")
# An article link: a dated or id-shaped leaf, not a directory or an index page.
ART_RE = re.compile(
    r"(t\d{8}_\d+\.s?html?|art_[0-9a-f]{8,}\.html|content_\d+\.s?html?|c_\d+\.html?|/c\.html|"
    r"/\d{6,8}/[\w-]+\.s?html?|/art/\d{4}/[\w/]+\.html|\d{14,}\w*\.html|ARTI\w+\.s?html|"
    r"post_\d+\.html|/\d{4}-\d{2}/\d{2}/[\w-]+\.s?html?)", re.I)

# Zones that time out from the droplet: fetching them only burns the run's time.
SKIP_ZONES = {"cq.gov.cn": "Chongqing *.cq.gov.cn times out from the droplet since 2026-09"}

# Audit tiers, in the order the task adds them. Site keys, not names, so a test can pin it.
GD_CITY_KEYS = {"gz", "zhuhai", "huizhou", "jiangmen", "zhongshan", "shantou", "zhaoqing",
                "shaoguan", "heyuan", "shanwei", "yangjiang", "zhanjiang", "chaozhou", "jieyang",
                "yunfu", "dongguan", "foshan", "maoming", "meizhou", "qingyuan"}
BIG_CITY_KEYS = {"sz", "wuhan", "nanjing", "suzhou"} | GD_CITY_KEYS
# A provincial portal (not a department, not a 人大): the 31 province-level keys we use.
PROVINCE_PORTALS = {"bj", "sh", "tianjin", "cq", "gd", "js", "zj", "fujian", "guizhou", "hainan",
                    "hebei", "hlj", "hunan", "jilin", "liaoning", "ningxia", "qinghai", "shandong",
                    "sichuan", "xinjiang", "xizang", "henan", "hubei", "anhui", "jiangxi", "shanxi",
                    "shaanxi", "gansu", "yunnan", "guangxi", "neimenggu", "nmg"}


def tier_of(site: dict) -> str:
    """-> '1 province' | '2 big city' | '3 provincial dept' | '4 city' | '5 district/bureau' | '0 central'."""
    k, lvl = site["site_key"], site.get("admin_level", "")
    if lvl == "central":
        return "0 central"
    if k in PROVINCE_PORTALS:
        return "1 province"
    if k in BIG_CITY_KEYS:
        return "2 big city"
    if lvl == "provincial":
        return "3 provincial dept"
    if lvl == "municipal":
        return "4 city"
    return "5 district/bureau"


def get(url: str) -> tuple[str, str]:
    """-> (html, error). Never raises."""
    try:
        return fetch(url, timeout=20, retries=1, headers=UA) or "", ""
    except Exception as exc:  # noqa: BLE001 - the error text IS the finding
        return "", f"{type(exc).__name__}: {exc}"[:120]


def anchors(html: str, base: str) -> list[tuple[str, str]]:
    out, seen = [], set()
    for href, inner in A_RE.findall(html):
        text = re.sub(r"\s+", "", TAG_RE.sub("", inner))
        m = re.search(r'title\s*=\s*["\']([^"\']+)', inner)
        if not text and m:
            text = m.group(1)
        if href.lower().startswith(("javascript", "mailto")):
            continue
        url = urljoin(base, href.strip())
        if (url, text) in seen:
            continue
        seen.add((url, text))
        out.append((url, text))
    return out


def verdict(html: str, err: str) -> tuple[str, int, int, int]:
    """-> (status, bytes, cjk, article_links)."""
    if err:
        return f"unreachable ({err})", 0, 0, 0
    b, cjk = len(html.encode("utf-8", "ignore")), len(CJK_RE.findall(html))
    arts = len({m.group(0) for m in ART_RE.finditer(html)})
    if b < 2000 or cjk < 50:
        return "stub (anti-bot shell or redirect)", b, cjk, arts
    if arts < 3:
        return "reachable, list is script-rendered or not a list", b, cjk, arts
    return "reachable", b, cjk, arts


def _root(host: str) -> str:
    parts = host.lower().split(":")[0].split(".")
    return ".".join(parts[-3:]) if parts[-2:] == ["gov", "cn"] else ".".join(parts[-2:])


def same_org(url: str, base_url: str) -> bool:
    return _root(urlsplit(url).netloc) == _root(urlsplit(base_url).netloc)


def skip_zone(url: str) -> str:
    host = urlsplit(url).netloc.lower().split(":")[0]
    for z, why in SKIP_ZONES.items():
        if host == z or host.endswith("." + z):
            return why
    return ""


def is_press(text: str) -> bool:
    return bool(text) and len(text) <= 16 and bool(PRESS_RE.search(text)) \
        and not NOT_PRESS_RE.search(text)


def is_news(text: str) -> bool:
    return bool(text) and len(text) <= 10 and bool(NEWS_RE.search(text)) and not is_press(text)


def find_candidates(html: str, page: str, base: str) -> tuple[list, list, list]:
    """One page -> (press candidates, generic-news columns, one-hop landings), each [(url, text)].
    Pure: pinned by tests/test_press_audit.py."""
    press, news, land = [], [], []
    for url, text in anchors(html, page):
        if not same_org(url, base) or url.rstrip("/") == base.rstrip("/"):
            continue
        if ART_RE.search(url):          # an article, not a column
            continue
        if is_press(text) or (MORE_RE.match(text or "") and PRESS_PATH_RE.search(urlsplit(url).path)):
            if url not in [c[0] for c in press]:
                press.append((url, text if is_press(text) else f"({text}) {urlsplit(url).path}"))
        elif is_news(text):
            if url not in [c[0] for c in news]:
                news.append((url, text))
        elif LANDING_RE.match(text) and url not in [c[0] for c in land]:
            land.append((url, text))
    return press, news, land


def held(conn, site_key: str, url: str) -> tuple[int, str]:
    """Documents we hold under the section's directory: (count, newest date_published)."""
    sp = urlsplit(url)
    _, pre = reg.norm_prefix(sp.path or "/")
    if pre == "/":
        return 0, ""
    n, newest = 0, ""
    for scheme in ("https", "http"):
        lo = f"{scheme}://{sp.netloc}{pre}"
        # range scan on the partial unique index: needs `url != ''` to be usable
        r = conn.execute("SELECT COUNT(*), MAX(substr(date_published,1,10)) FROM documents "
                         "WHERE url != '' AND url >= ? AND url < ?", (lo, lo + "￿")).fetchone()
        n += r[0] or 0
        newest = max(newest, r[1] or "")
    return n, newest


def audit_site(s: dict, conn_factory, args) -> list[dict]:
    k = s["site_key"]
    base = s["base_url"].rstrip("/") + "/"
    common = {"site_key": k, "name": s["name"], "tier": tier_of(s), "module": s["module"],
              "homepage": base}
    blank = {"homepage_status": "", "found_via": "", "press_text": "", "press_url": "",
             "press_status": "", "bytes": 0, "cjk": 0, "article_links": 0, "in_config": "",
             "held": 0, "held_newest": "", "example": "", "probe_listed": "", "probe_held": "",
             "probe_newest": "", "probe_body_median": "", "probe_bodies": "", "other_news": ""}
    why = skip_zone(base)
    if why and args.skip_zones:
        return [{**common, **blank, "homepage_status": f"blocked (zone: {why})",
                 "press_status": "blocked"}]
    html, err = get(base)
    hstatus, hb, hcjk, _ = verdict(html, err)
    hs = f"{hstatus} [{hb}B/{hcjk}cjk]"
    cfg_paths = " ".join(sec["config_path"] for sec in s["sections"])
    press, news, land = ([], [], []) if err else find_candidates(html, base, base)
    via = {u: "homepage" for u, _ in press}
    if not press and not err and args.hops:
        land.sort(key=lambda c: 0 if SITEMAP_RE.search(c[1]) else 1)
        for lurl, ltext in land[:args.hops]:
            time.sleep(args.delay)
            lh, lerr = get(lurl)
            if lerr:
                continue
            p2, n2, _ = find_candidates(lh, lurl, base)
            for u, t in p2:
                if u not in via:
                    press.append((u, t))
                    via[u] = f"hop:{ltext}"
            for u, t in n2:
                if u not in [c[0] for c in news]:
                    news.append((u, t))
            if press:
                break
    other = []
    for nurl, ntext in news[:2]:
        if args.news_volume:
            time.sleep(args.delay)
            nh, nerr = get(nurl)
            _, _, _, arts = verdict(nh, nerr)
            other.append(f"{ntext} {nurl} ({'err' if nerr else arts} links)")
        else:
            other.append(f"{ntext} {nurl}")
    blank["other_news"] = " | ".join(other)
    if not press:
        return [{**common, **blank, "homepage_status": hs,
                 "press_status": "no press link (homepage + one hop)" if not err else "homepage unreachable"}]
    conn = conn_factory()
    rows = []
    for url, text in press[:args.max_candidates]:
        time.sleep(args.delay)
        ph, perr = get(url)
        st, b, cjk, arts = verdict(ph, perr)
        ex = ""
        for aurl, _t in anchors(ph, url):
            if ART_RE.search(aurl) and same_org(aurl, base):
                ex = aurl
                break
        n, newest = held(conn, k, url)
        _, pre = reg.norm_prefix(urlsplit(url).path or "/")
        in_cfg = "yes" if pre != "/" and pre.strip("/") in cfg_paths else "no"
        row = {**common, **blank, "homepage_status": hs, "found_via": via.get(url, ""),
               "press_text": text, "press_url": url, "press_status": st, "bytes": b, "cjk": cjk,
               "article_links": arts, "in_config": in_cfg, "held": n, "held_newest": newest,
               "example": ex}
        if args.probe and not perr:
            import probe_section
            pr = probe_section.probe(url, conn, args.bodies)
            lens = [L for _d, L, _t, _u in pr["bodies"] if L >= 0]
            row.update({"probe_listed": pr["listed"], "probe_held": pr["held"],
                        "probe_newest": pr["newest"],
                        "probe_body_median": int(statistics.median(lens)) if lens else "",
                        "probe_bodies": ";".join(str(L) for L in lens)})
        rows.append(row)
    return rows


FIELDS = ["site_key", "name", "tier", "module", "homepage", "homepage_status", "found_via",
          "press_text", "press_url", "press_status", "bytes", "cjk", "article_links",
          "in_config", "held", "held_newest", "example", "probe_listed", "probe_held",
          "probe_newest", "probe_body_median", "probe_bodies", "other_news"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "documents.db"))
    ap.add_argument("--site", action="append", help="repeatable; default = every site of --level")
    ap.add_argument("--level", default="central",
                    help="comma-separated admin levels (central, provincial, municipal, district, department)")
    ap.add_argument("--tier", help="comma-separated tier numbers to keep (1-5, see tier_of)")
    ap.add_argument("--out")
    ap.add_argument("--dump-nav", metavar="SITE", help="print every homepage link of one site and exit")
    ap.add_argument("--max-candidates", type=int, default=4)
    ap.add_argument("--hops", type=int, default=4, help="landing pages searched when the homepage names no press column (0 = off)")
    ap.add_argument("--probe", action="store_true", help="run probe_section on each candidate (rows / held / bodies)")
    ap.add_argument("--bodies", type=int, default=2, help="with --probe: article bodies fetched per candidate")
    ap.add_argument("--news-volume", action="store_true", help="fetch the generic news columns to count their article links")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--no-skip-zones", dest="skip_zones", action="store_false")
    args = ap.parse_args()

    sites = reg.collect()
    sites.pop("__import_errors__", None)
    if args.dump_nav:
        s = sites[args.dump_nav]
        html, err = get(s["base_url"])
        print(s["base_url"], len(html), err)
        for url, text in anchors(html, s["base_url"]):
            if text and same_org(url, s["base_url"]):
                print(f"  {text[:24]:26} {url}")
        return 0

    levels = {x.strip() for x in args.level.split(",") if x.strip()}
    keys = args.site or sorted(k for k, s in sites.items() if s["admin_level"] in levels)
    if args.tier:
        want = {t.strip() for t in args.tier.split(",")}
        keys = [k for k in keys if tier_of(sites[k]).split()[0] in want]
    keys.sort(key=lambda k: (tier_of(sites[k]), k))
    local = threading.local()

    def conn_factory():
        if not hasattr(local, "conn"):
            local.conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True, timeout=60,
                                         check_same_thread=False)
            local.conn.execute("PRAGMA busy_timeout=60000")
        return local.conn

    out_lock = threading.Lock()
    fh = open(args.out, "w", newline="") if args.out else None
    w = csv.DictWriter(fh, fieldnames=FIELDS) if fh else None
    if w:
        w.writeheader()
    print(f"auditing {len(keys)} sites with {args.workers} workers", flush=True)

    def one(k):
        try:
            rows = audit_site(sites[k], conn_factory, args)
        except Exception as exc:  # noqa: BLE001 - one site must not end the run
            rows = [{"site_key": k, "name": sites[k]["name"], "tier": tier_of(sites[k]),
                     "press_status": f"audit error {type(exc).__name__}: {exc}"[:160]}]
        with out_lock:
            for r in rows:
                print(f"{r.get('tier','')[:1]} {k:14} {r.get('found_via','')[:12]:12} "
                      f"{r.get('press_text','')[:10]:10} {r.get('press_status','')[:30]:30} "
                      f"listed={r.get('probe_listed','')} held={r.get('held',0)} "
                      f"body~{r.get('probe_body_median','')} {r.get('press_url','')}", flush=True)
            if w:
                w.writerows(rows)
                fh.flush()
        return k

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        list(ex.map(one, keys))
    if fh:
        fh.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
