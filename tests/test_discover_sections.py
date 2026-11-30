"""Section discovery (scripts/discover_sections.py): the normalizer, the diff, and the
write path. No network: the fetcher is injected.

The properties the job's claim depends on:
  * a nav link normalizes to the SAME (host, directory) key the registry matches with,
    whatever listing filename, scheme or www. prefix it carries;
  * articles, files, off-site links and chrome never become candidates;
  * a column a crawler declares, or that we hold documents under, or that the
    known-missing YAML already records, is never reported as `new`;
  * a stub homepage (CN gov sites answer 200 with a ~1 KB shell) yields nothing,
    not "this site has no sections";
  * the table write is an upsert that keeps first_seen.
"""
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import discover_sections as ds  # noqa: E402

PAGE = "https://www.mee.gov.cn/"
ZONE = "mee.gov.cn"


@pytest.mark.parametrize("href,want", [
    ("/ywdt/gsgg/", ("mee.gov.cn", "/ywdt/gsgg/")),
    ("/ywdt/gsgg/index.shtml", ("mee.gov.cn", "/ywdt/gsgg/")),          # listing file stripped
    ("http://www.mee.gov.cn/ywdt/gsgg/", ("mee.gov.cn", "/ywdt/gsgg/")),  # scheme ignored
    ("https://mee.gov.cn/ywdt/gsgg/list.html", ("mee.gov.cn", "/ywdt/gsgg/")),  # www. folded
    ("./xxgk/", ("mee.gov.cn", "/xxgk/")),
    ("https://permit.mee.gov.cn/zcfg/", ("permit.mee.gov.cn", "/zcfg/")),  # same zone, subdomain
])
def test_normalize_to_the_registry_key(href, want):
    url, host, pre = ds.normalize(href, PAGE, ZONE)
    assert (host, pre) == want
    assert url.startswith("http")


@pytest.mark.parametrize("href", [
    "javascript:void(0)", "mailto:a@b.cn", "#top", "",
    "/xxgk2018/xxgk/xxgk03/202611/t20261124_123456.html",   # t-date article
    "/art/2026/11/24/art_1_2.html",                          # /art/ article
    "/zcwj/content_7086500.htm",                             # content_N
    "/upload/2026/a.pdf",                                    # file
    "/chinatax/n810219/n810724/c5248617/content.html",       # TRS content page
    "/safe/2017/0707/6082.html",                             # /YYYY/MMDD/ article
    "/hudongjiaoliu/gkhf/2025-12-31/37509.html",             # dated directory
    "/${url}",                                               # an unrendered template
    "https://www.gov.cn/zhengce/",                           # another site
    "/",                                                     # the root is not a column
    "/a/b/c/d/e/",                                           # deeper than MAX_DEPTH
])
def test_normalize_rejects_non_columns(href):
    assert ds.normalize(href, PAGE, ZONE) is None


@pytest.mark.parametrize("label,path,chrome", [
    ("无障碍浏览", "/wza/", True), ("网站地图", "/sitemap/", True), ("English", "/", True),
    ("登录", "/", True), ("繁", "/ht/", True), ("全国排污许可证管理信息平台", "/", True),
    ("首页", "/", True), ("通知公告", "/tzgg/", False), ("新闻发布", "/xwfb/", False),
    ("政策解读", "/english/zcjd/", True),                  # an English-edition path
])
def test_chrome_ignore_list(label, path, chrome):
    assert ds.is_chrome(label, path) is chrome


NAV = """<html><body>
<ul class="nav">
 <li><a href="/">首页</a></li>
 <li><a href="/xxgk/">政府信息公开</a></li>
 <li><a href="/ywdt/gsgg/index.shtml" title="公示公告">公示公告</a></li>
 <li><a href="/ywdt/gsgg/">公示公告(dup)</a></li>
 <li><a href="/zcwj/"><span>政策</span>文件</a></li>
 <li><a href="/wza/">无障碍</a></li>
 <li><a href="/en/">English</a></li>
 <li><a href="/ywdt/xwfb/202611/t20261124_1.shtml">一条新闻标题</a></li>
 <li><a href="https://www.gov.cn/">中国政府网</a></li>
 <li><a href="/ywdt/hjywnews/"><img src="x.png"></a></li>
</ul>""" + "环境" * 1000 + "</body></html>"


def test_extract_links_dedups_and_flags_chrome():
    c = ds.extract_links(NAV, PAGE, ZONE)
    got = {(x["prefix"], x["label"], x["chrome"]) for x in c}
    assert ("/xxgk/", "政府信息公开", False) in got
    assert ("/zcwj/", "政策 文件", False) in got
    assert ("/wza/", "无障碍", True) in got
    assert ("/en/", "English", True) in got
    assert sum(1 for x in c if x["prefix"] == "/ywdt/gsgg/") == 1          # deduplicated
    assert not any("t2026" in x["url"] for x in c)                        # no article
    assert not any(x["host"] == "gov.cn" for x in c)                      # no other site
    assert not any(x["prefix"] == "/ywdt/hjywnews/" for x in c)           # image-only link


def _site():
    return {"site_key": "mee", "base_url": "https://www.mee.gov.cn", "admin_level": "central",
            "sections": [{"name": "政策文件", "prefixes": [("", "/zcwj/")]}]}


def test_classify_precedence():
    dec = ds.declared_index(_site())
    held = {("mee.gov.cn", "/ywdt/gsgg/"): 12}
    known = [("", "/ywdt/xwfb/", "missing")]

    def cls(pre, label="x", chrome=False):
        return ds.classify({"host": "mee.gov.cn", "prefix": pre, "label": label, "chrome": chrome},
                           dec, held, known)[0]
    assert cls("/zcwj/") == "declared"
    assert cls("/zcwj/gfxwj/") == "declared"            # a leaf under a declared landing
    assert cls("/ywdt/xwfb/") == "ignored"              # already in the known-missing YAML
    assert cls("/ywdt/gsgg/") == "held"
    assert cls("/ywgz/hjyj/") == "new"
    assert cls("/zcwj/", chrome=True) == "ignored"      # chrome wins over everything


def test_known_missing_index_reads_paths_and_example_urls(tmp_path):
    y = tmp_path / "k.yaml"
    y.write_text("""sections:
  - site_key: gov
    path: /xinwen/<year>zccfh/<n>/ , /zhuanti/
    example_url: https://www.gov.cn/xinwen/2026zccfh/10/index.htm
    status: missing
""", encoding="utf-8")
    k = ds.known_missing_index(y)["gov"]
    assert ("", "/zhuanti/", "missing") in k
    assert ("gov.cn", "/xinwen/2026zccfh/10/", "missing") in k
    assert not any("<" in p for _h, p, _s in k)          # placeholders skipped


def test_stub_homepage_yields_nothing_and_is_recorded():
    def stub_fetch(url):
        return "<html>请开启JavaScript</html>", ""
    res = ds.discover_site(_site(), fetcher=stub_fetch, delay=0)
    assert res["candidates"] == []
    assert res["pages"][0]["stub"] is True


def test_one_hop_into_a_landing():
    landing = "<a href='/xxgk/zcfb/'>政策发布</a><a href='/xxgk/xzcf/'>行政处罚</a>" + "公开" * 1000

    def fetch(url):
        return (landing if url.endswith("/xxgk/") else NAV), ""
    res = ds.discover_site(_site(), fetcher=fetch, delay=0)
    pres = {c["prefix"] for c in res["candidates"]}
    assert {"/xxgk/zcfb/", "/xxgk/xzcf/"} <= pres
    assert [p["url"] for p in res["pages"]][1].endswith("/xxgk/")


def _held_db(path):
    conn = sqlite3.connect(str(path), timeout=30)
    conn.execute("PRAGMA busy_timeout=30000")
    conn.executescript("""
        CREATE TABLE documents (id INTEGER PRIMARY KEY, site_key TEXT, body_text_cn TEXT, url TEXT);
        CREATE UNIQUE INDEX idx_documents_url ON documents(url) WHERE url != '';
    """)
    conn.executemany("INSERT INTO documents (site_key, body_text_cn, url) VALUES (?,?,?)", [
        ("mee", "x", "https://www.mee.gov.cn/ywdt/gsgg/202611/t20261124_1.shtml"),
        ("mee", "x", "https://www.mee.gov.cn/ywdt/gsgg/202611/t20261125_2.shtml"),
        ("other", "x", "https://www.mee.gov.cn/ywgz/hjyj/202611/t20261125_3.shtml"),
    ])
    conn.commit()
    return conn


def test_held_families_counts_ancestor_dirs_per_site(tmp_path):
    conn = _held_db(tmp_path / "h.db")
    fam = ds.held_families(conn, {"mee"})
    conn.close()
    assert fam["mee"][("mee.gov.cn", "/ywdt/gsgg/")] == 2
    assert fam["mee"][("mee.gov.cn", "/ywdt/")] == 2
    assert ("mee.gov.cn", "/ywgz/hjyj/") not in fam["mee"]      # another site's row


def test_run_and_write_path_upserts_keeping_first_seen(tmp_path):
    db = tmp_path / "w.db"
    conn = _held_db(db)
    held = ds.held_families(conn, {"mee"})
    conn.close()

    def fetch(url):
        return NAV, ""
    rows, meta = ds.run([_site()], held, {}, "2026-11-30", budget=60, workers=1, hops=0,
                        fetcher=fetch, delay=0)
    st = {r["prefix"]: r["status"] for r in rows}
    assert st["/zcwj/"] == "declared" and st["/ywdt/gsgg/"] == "held"
    assert st["/xxgk/"] == "new" and st["/wza/"] == "ignored"
    ds.write_table(db, rows, meta)
    rows2, meta2 = ds.run([_site()], held, {}, "2026-12-07", budget=60, workers=1, hops=0,
                          fetcher=fetch, delay=0)
    ds.write_table(db, rows2, meta2)                     # second run: upsert, not append
    c = sqlite3.connect(str(db), timeout=30)
    c.execute("PRAGMA busy_timeout=30000")
    n = c.execute("SELECT COUNT(*) FROM section_discovery").fetchone()[0]
    fs, ls = c.execute("SELECT first_seen, last_seen FROM section_discovery "
                       "WHERE prefix='/xxgk/'").fetchone()
    # documents untouched by the write
    assert c.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 3
    assert int(dict(c.execute("SELECT k, v FROM section_discovery_meta"))["new"]) >= 1
    c.close()
    assert n == len(rows) and (fs, ls) == ("2026-11-30", "2026-12-07")


def test_target_sites_are_central_and_provincial_portals_only():
    sites = {
        "mee": {"site_key": "mee", "base_url": "https://www.mee.gov.cn", "admin_level": "central"},
        "hunan": {"site_key": "hunan", "base_url": "https://www.hunan.gov.cn", "admin_level": "provincial"},
        "fj_jyt": {"site_key": "fj_jyt", "base_url": "https://jyt.fujian.gov.cn",
                   "admin_level": "provincial", "group": "dept"},
        "sz": {"site_key": "sz", "base_url": "https://www.sz.gov.cn", "admin_level": "municipal"},
    }
    assert [s["site_key"] for s in ds.target_sites(sites)] == ["hunan", "mee"]
    assert [s["site_key"] for s in ds.target_sites(sites, only="sz")] == ["sz"]


@pytest.mark.parametrize("label,cmp", [
    ("通知公告", 3), ("新闻发布会", 3), ("行政处罚", 3), ("政策解读", 3),
    ("地方动态", 1), ("视频新闻", -1), ("专题专栏", -2), ("理论学习", -2),
])
def test_score_ranks_instrument_columns_first(label, cmp):
    assert ds.score(label) == cmp


def test_service_pages_are_chrome():
    for label in ("组织机构", "政务服务", "互动交流", "常用电话"):
        assert ds.is_chrome(label)


def test_admin_page_shows_the_discovery_panel(tmp_path, monkeypatch):
    """/admin/sections reads section_discovery (status new) into its own panel and beside
    the site, and renders when the table is absent."""
    import build_section_registry as reg
    from contextlib import asynccontextmanager
    import aiosqlite
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from web.database import SQLiteDB
    from web.routers import pages

    db = tmp_path / "page.db"
    c = sqlite3.connect(str(db), timeout=30)
    c.execute("CREATE TABLE sites (site_key TEXT PRIMARY KEY, name TEXT, base_url TEXT, admin_level TEXT)")
    c.close()
    reg.write_table(db, [{"site_key": "mee", "site_name": "MEE", "admin_level": "central", "module": "mee",
                          "schedule": "nightly", "kind": "site", "section_key": "", "name": "MEE",
                          "docs": 3, "with_body": 3, "newest": "2026-11-24", "staleness": "fresh"}],
                    {"built_at": "t", "sites": 1, "sections": 0})

    async def fake_stats(_db):
        return {"total": 0, "site_count": 0}
    monkeypatch.setattr(pages, "get_stats", fake_stats)

    @asynccontextmanager
    async def lifespan(app):
        conn = await aiosqlite.connect(f"file:{db}?mode=ro", uri=True)
        conn.row_factory = aiosqlite.Row
        app.state.db = SQLiteDB(conn)
        yield
        await conn.close()

    app = FastAPI(lifespan=lifespan)
    app.include_router(pages.router)
    with TestClient(app) as client:                         # before the first weekly run
        r = client.get("/admin/sections")
        assert r.status_code == 200 and "not built yet" in r.text

    rows = [{"site_key": "mee", "url": "https://www.mee.gov.cn/ywdt/gsgg/", "label": "公示公告",
             "host": "mee.gov.cn", "prefix": "/ywdt/gsgg/", "admin_level": "central",
             "first_seen": "2026-11-30", "last_seen": "2026-11-30", "status": "new", "reason": "",
             "held_docs": 0, "score": 3},
            {"site_key": "mee", "url": "https://www.mee.gov.cn/wza/", "label": "无障碍",
             "host": "mee.gov.cn", "prefix": "/wza/", "admin_level": "central",
             "first_seen": "2026-11-30", "last_seen": "2026-11-30", "status": "ignored", "reason": "chrome",
             "held_docs": 0, "score": 0}]
    ds.write_table(db, rows, {"built_at": "2026-11-30 03:00 UTC", "sites_probed": "1",
                              "sites_stub_or_error": "0", "per_site": {}})
    with TestClient(app) as client:
        html = client.get("/admin/sections").text
        assert "Undeclared sections found" in html and "公示公告" in html
        assert "无障碍" not in html                            # ignored rows never shown
        assert "In the site&#39;s navigation" in html or "In the site's navigation" in html
