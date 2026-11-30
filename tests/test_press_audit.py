"""press_section_audit.py, generalized 2026-11-30 to every level: pure parts, no network.

Each test pins a way the machine pass was wrong before it was fixed:
  * a homepage whose ONLY link to the press column is "查看更多>" (武汉 /zwgk/xwfbh/) read
    as "no press link";
  * a press column one level down (江门, 揭阳 under 政务公开) needs the one-hop landing, and
    a 网站地图 lists every column, so it is searched first;
  * 政策发布 / 数据发布 contain 发布 and are not press sections;
  * the generic news columns are reported, never proposed.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "rnd" / "discovery"))

import press_section_audit as A  # noqa: E402

BASE = "https://www.wuhan.gov.cn/"


def test_more_link_on_a_press_path_is_a_candidate():
    html = ('<a href="/zwgk/xwfbh/">查看更多&gt;</a>'
            '<a href="/zwgk/xwfbh/202611/t20261127_2886216.shtml">视频丨武汉市政府新闻办召开...</a>'
            '<a href="/sy/gzdt/">查看更多&gt;</a>')
    press, news, land = A.find_candidates(html, BASE, BASE)
    assert [u for u, _ in press] == ["https://www.wuhan.gov.cn/zwgk/xwfbh/"]
    # the article link is not a column, and a "more" link on a non-press path is nothing
    assert all("t20261127" not in u for u, _ in press + news + land)


def test_labels_that_contain_fabu_but_are_not_press():
    html = ('<a href="/zhengce/list">政策发布</a><a href="/zwgk/sjfb/">数据发布</a>'
            '<a href="/hdjl/xwfbh/">新闻发布会</a><a href="/qwfb/">权威发布</a>')
    press, _, _ = A.find_candidates(html, BASE, BASE)
    assert [t for _, t in press] == ["新闻发布会", "权威发布"]


def test_generic_news_columns_are_reported_not_proposed():
    html = '<a href="/xw/gzdt/">工作动态</a><a href="/xw/tpxw/">图片新闻</a><a href="/xw/xwfbh/">新闻发布会</a>'
    press, news, _ = A.find_candidates(html, BASE, BASE)
    assert [t for _, t in press] == ["新闻发布会"]
    assert [t for _, t in news] == ["工作动态", "图片新闻"]


def test_sitemap_is_a_landing_and_other_orgs_are_ignored():
    html = ('<a href="/zwgk/">政务公开</a><a href="/qt/wzdt/">网站地图</a>'
            '<a href="https://www.gov.cn/xwfbh/">新闻发布会</a>')
    press, _, land = A.find_candidates(html, BASE, BASE)
    assert press == []                                   # gov.cn is another organisation
    assert ("https://www.wuhan.gov.cn/qt/wzdt/", "网站地图") in land
    land.sort(key=lambda c: 0 if A.SITEMAP_RE.search(c[1]) else 1)
    assert land[0][1] == "网站地图"


def test_tiers_follow_the_task_order():
    t = lambda k, lvl: A.tier_of({"site_key": k, "admin_level": lvl})  # noqa: E731
    assert t("gd", "provincial") == "1 province"
    assert t("bj", "provincial") == "1 province"
    assert t("gz", "municipal") == "2 big city"
    assert t("sz", "municipal") == "2 big city"
    assert t("gdnr", "provincial") == "3 provincial dept"
    assert t("yantai", "municipal") == "4 city"
    assert t("szft", "district") == "5 district/bureau"
    assert t("samr", "central") == "0 central"


def test_chongqing_zone_is_skipped_not_fetched():
    assert A.skip_zone("https://fzggw.cq.gov.cn/")
    assert A.skip_zone("https://www.cq.gov.cn/")
    assert not A.skip_zone("https://www.cqyz.gov.cn/")   # 渝中 is its own domain
