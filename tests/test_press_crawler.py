"""crawlers/press.py (2026-11-30): press sections of sub-national sites. No network.

Pins:
  * the registry's integrity: every entry crawls INTO a site some other crawler owns,
    and build_section_registry sees the column as a section OF THAT SITE without the
    site changing module (so its schedule is still read from its own crawler);
  * the per-entry dialects: 北京's /shipin/Interviewlive/<n>.html rows (no govcms
    dialect) and its transcript container (the generic extractor returns the 162-char
    header); 上海's press hall also links its 发言人简介 pages in the same dialect;
  * the site row is created only when absent (gkmlpt keeps its sid there).
"""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from crawlers import press  # noqa: E402

BJ_LIST = """<ul>
<li><a href="https://www.beijing.gov.cn/shipin/Interviewlive/1468.html" target="_blank"><img src="a.jpg"></a>
<a href="https://www.beijing.gov.cn/shipin/Interviewlive/1468.html" title="“首都开局起步‘十五五’”系列主题新闻发布会——丰台">“首都开局...</a><span>2026-11-10</span></li>
<li><a href="/shipin/Interviewlive/1456.html">2026年三季度北京经济运行情况新闻发布会</a><span>2026-10-21</span></li>
<li><a href="https://www.beijing.gov.cn/shipin/szfxwfbh/">市政府新闻发布会</a></li>
<li><a href="https://other.example.cn/shipin/Interviewlive/9.html">elsewhere</a></li>
</ul>"""


def test_link_rows_reads_an_entry_dialect_and_keeps_the_titled_anchor():
    rows = press.link_rows(BJ_LIST, "https://www.beijing.gov.cn/shipin/szfxwfbh/",
                           r"/shipin/Interviewlive/\d+\.html$")
    assert [r["url"].rsplit("/", 1)[1] for r in rows] == ["1468.html", "1456.html"]
    assert rows[0]["title"].startswith("“首都开局起步")       # title attr of the 2nd anchor
    assert rows[0]["date"] == "2026-11-10"
    assert rows[1]["date"] == "2026-10-21"


BJ_PAGE = """<div class="content"><p>您的当前位置： 视频北京 -> 访谈 -> 新闻发布会 来源：首都之窗 发布时间：2026-10-21</p></div>
<div class="interviewSlid interviewText"><ul class="textList" id="interviewTextList">
<li class="textItem"><div class="authorBar"><span>主持人</span></div><div>叶昶：女士们、先生们，大家下午好！欢迎出席北京市人民政府新闻办公室召开的新闻发布会。</div></li>
<li class="textItem"><div class="authorBar"><span>嘉宾</span></div><div>朱燕南：前三季度，全市经济运行总体平稳、稳中有进，地区生产总值同比增长，规模以上工业增加值增长，社会消费品零售总额增长。</div></li>
</ul></div>"""


def test_body_re_reads_the_transcript_not_the_header():
    body = press.body_of(BJ_PAGE, {"body_re": r'id="interviewTextList"'})
    assert "朱燕南" in body and "来源：首都之窗" not in body
    assert body.count("\n") >= 1                     # one line per speaker turn


SH_LIST = """<a href="/nw9822/20261015/3831d484ce5f4a02864041504a5626f6.html" title="市政府新闻发布会介绍2026北外滩国际航运论坛">x</a><span>2026-10-15</span>
<a href="/nw9824/20250306/b7d727e4ed1b4ccb83879a4edc999096.html" title="陈怡群（女）简介">y</a><span>2025-03-06</span>"""


def test_include_drops_the_spokesperson_bios():
    cfg = {"include": r"/nw9822/"}
    rows = press.list_rows(SH_LIST, "https://www.shanghai.gov.cn/nw9819/index.html", False, cfg)
    assert all("/nw9822/" in r["url"] for r in rows)
    unfiltered = press.list_rows(SH_LIST, "https://www.shanghai.gov.cn/nw9819/index.html", False, {})
    assert len(unfiltered) >= len(rows)


def test_registry_integrity():
    import build_section_registry as reg
    sites = reg.collect()
    sites.pop("__import_errors__", None)
    assert press.PRESS_SITES, "registry is empty"
    for key, cfg in press.PRESS_SITES.items():
        sk = cfg["site_key"]
        assert sk in sites, f"{key}: site_key {sk} is not a site any crawler declares"
        assert sites[sk]["module"] != "press", f"{key}: {sk} must stay owned by its own crawler"
        assert cfg["press_tier"] in (1, 2, 3, 4, 5), key
        assert cfg["admin_level"] == sites[sk]["admin_level"], f"{key}: level differs from {sk}"
        assert "tier" not in cfg and "group" not in cfg, f"{key}: would alter {sk}'s schedule"
        for sec in cfg["sections"]:
            assert re.match(r"https?://", sec), f"{key}: section must be an absolute URL"
        for k in ("link_re", "include", "exclude_title", "body_re"):
            if cfg.get(k):
                re.compile(cfg[k])
        # the column is now a declared section of the site
        declared = " ".join(s["config_path"] for s in sites[sk]["sections"])
        for sec in cfg["sections"]:
            assert sec in declared, f"{key}: {sec} not attributed to {sk}"


def test_entries_select_by_tier_and_by_site_key():
    some = next(iter(press.PRESS_SITES))
    sk = press.PRESS_SITES[some]["site_key"]
    assert some in press.entries(keys={sk})
    assert some in press.entries(tiers={str(press.PRESS_SITES[some]["press_tier"])})
    assert press.entries(tiers={"9"}) == []


def test_site_row_is_created_only_when_absent(tmp_path):
    conn = sqlite3.connect(tmp_path / "t.db")
    conn.execute("CREATE TABLE sites (site_key TEXT PRIMARY KEY, name TEXT, base_url TEXT, "
                 "admin_level TEXT, sid TEXT, tree_json TEXT, last_crawled TEXT)")
    conn.execute("INSERT INTO sites VALUES ('gz','Guangzhou','http://www.gz.gov.cn','municipal','200001','[1]','x')")
    cfg = {"site_key": "gz", "name": "广州 新闻发布会", "base_url": "https://www.gz.gov.cn",
           "admin_level": "municipal"}
    press._ensure_site(conn, cfg)
    assert conn.execute("SELECT sid, tree_json, name FROM sites WHERE site_key='gz'").fetchone() == \
        ("200001", "[1]", "Guangzhou")
    press._ensure_site(conn, {**cfg, "site_key": "newsite"})
    assert conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 2


WH_LIST = """<ul><li><script>
    var url = "";
    if (url == "" || !url.startsWith("http")) { url = "" }
    if (url == "" || !url.startsWith("http")) { url = "./202611/t20261127_2886216.shtml" }
    var title = "视频丨武汉市政府新闻办召开卫生健康事业发展“十五五”规划新闻发布会";
    if (title == "") { title = ""; }
    document.writeln("<a href=" + url + " target='_blank' title=" + title + ">");
    document.writeln(title);
</script></li>
<li><script>var url = "https://other.example.cn/x.shtml"; var title = "外站"; document.writeln(title);</script></li>
<li><script>var cfg = {a: 1};</script></li></ul>"""


def test_footer_links_in_the_row_dialect_are_dropped():
    html = ('<a href="/yw/content/post_100915.html">关于本网</a><span>2026-01-01</span>'
            '<a href="/zrzyt/hdjl/zxts/ftsl/202507/t20250731_1.html">湖南自然资源资产组合供应按下“快进键”</a>'
            '<span>2025-07-31</span><a href="/zrzyt/202001/t20200101_2.html">版权声明</a>')
    rows = press.list_rows(html, "http://zrzyt.hunan.gov.cn/zrzyt/hdjl/zxts/ftsl/index.html", False, {})
    assert [r["title"] for r in rows] == ["湖南自然资源资产组合供应按下“快进键”"]


def test_script_rows_reads_document_writeln_lists():
    rows = press.script_rows(WH_LIST, "https://www.wuhan.gov.cn/zwgk/xwfbh/")
    assert rows == [{"url": "https://www.wuhan.gov.cn/zwgk/xwfbh/202611/t20261127_2886216.shtml",
                     "title": "视频丨武汉市政府新闻办召开卫生健康事业发展“十五五”规划新闻发布会",
                     "date": "2026-11-27"}]


def test_button_text_is_not_a_title():
    assert press._GENERIC_TITLE.match("图文实录>>")
    assert not press._GENERIC_TITLE.match("《关于加强海外专利布局的实施意见》新闻发布会")
    page = '<meta name="ArticleTitle" content="2025年江苏省生态环境状况新闻发布会"><title>x_江苏省人民政府</title>'
    assert press.page_title(page) == "2025年江苏省生态环境状况新闻发布会"
    assert press.page_title("<title>某某新闻发布会_江苏省人民政府</title>") == "某某新闻发布会"


def test_a_borrowing_module_never_owns_the_site():
    """The owner may come before OR after the borrower in module order (press < shanghai)."""
    import types
    import build_section_registry as reg
    owner = types.ModuleType("crawlers.shanghai")
    owner.SITE_KEY = "sh"
    owner.SECTIONS = {"gfxwj": "/nw12344/"}
    owner.BASE_URL = "https://www.shanghai.gov.cn"
    borrower = types.ModuleType("crawlers.press")
    borrower.BORROWS_SITES = True
    borrower.PRESS_SITES = {
        "sh_xwfbh": {"site_key": "sh", "name": "x", "admin_level": "provincial",
                     "base_url": "https://www.shanghai.gov.cn",
                     "sections": ["https://www.shanghai.gov.cn/nw9819/index.html"]},
        "gz_xwfbh": {"site_key": "gz", "name": "y", "admin_level": "municipal",
                     "base_url": "https://www.gz.gov.cn",
                     "sections": ["https://www.gz.gov.cn/zt/x/index.html"]}}
    gk = types.ModuleType("crawlers.gkmlpt")
    gk.SITES = {"gz": {"name": "Guangzhou", "base_url": "http://www.gz.gov.cn", "admin_level": "municipal"}}
    for order in ([borrower, owner, gk], [owner, gk, borrower]):
        sites = reg.collect(modules=order)
        assert sites["sh"]["module"] == "shanghai"
        assert sites["sh"]["structure"] == "sections"
        assert len(sites["sh"]["sections"]) == 2
        assert sites["gz"]["module"] == "gkmlpt"
        assert sites["gz"]["structure"] == "unknown"        # gkmlpt still declares no sections
        assert len(sites["gz"]["sections"]) == 1             # but the press column is declared
