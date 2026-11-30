"""Press-conference sections added 2026-11-30: pure parsers, no network.

Each test pins a trap hit while building the section, so a later "simplification"
that reintroduces it fails here rather than as months of bodiless rows:

  gov     吹风会 mini-sites: a stale 文字实录 link to ANOTHER briefing in the 2023
          template; zero-padded 01-09 in 2017-2019; early-2018 transcripts framed
          in an iframe; nested <div>s inside online_list.
  mofcom  新闻发布会 rows have no [date] span (the zcfb parser reads 0 rows); the
          /lsxwfbh/ archive is a 2023 RE-POST whose URL year and PubDate are wrong;
          its transcript lives in an iframe.
  ndrc    网上直播 rows carry ?code=&state=123 (wenzi.json then is not JSON); most
          rows are other hosts; the nightly page cap must yield to --max-pages.
  mee     /ywdt/ uses a picture-list template the <span class="date"> parser misses.
  miit    jpaas column rows mix http:// and https:// hrefs.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crawlers import gov, mee, miit, mofcom, ndrc, xinhua  # noqa: E402
from crawlers.press_text import balanced_div, div_text  # noqa: E402

# --------------------------------------------------------------------------- gov

INDEX_2023 = """<html><head><title>国务院政策例行吹风会（2023年4月27日）_中国政府网</title></head><body>
<p>国务院新闻办公室2023年4月27日10时举行国务院政策例行吹风会，请人力资源社会保障部副部长俞家栋
介绍"优化调整稳就业政策措施 全力促发展惠民生"有关情况，并答记者问。</p>
<a href="/xinwen/2022zccfh/6/wzsl.htm" target="_blank">文字实录</a>
<a href="./wzsl/" target="_blank">文字实录</a>
<a href="./wzsl/">全部文字&gt;&gt;</a>
</body></html>"""


def test_gov_transcript_link_ignores_another_briefings_link():
    url = "https://www.gov.cn/xinwen/2023zccfh/5/index.htm"
    assert gov.briefing_transcript_url(INDEX_2023, url) == "https://www.gov.cn/xinwen/2023zccfh/5/wzsl/"
    # even without the 全部文字 anchor, the foreign 文字实录 link must not win
    no_full = INDEX_2023.replace('<a href="./wzsl/">全部文字&gt;&gt;</a>', "")
    assert gov.briefing_transcript_url(no_full, url) == "https://www.gov.cn/xinwen/2023zccfh/5/wzsl/"


def test_gov_transcript_link_2024_layout_lives_outside_the_index_dir():
    html = '<a href="../../../zccfh/2026nzccfh/20260914/wzsl/202609/content_7081134.htm">查看全文</a>'
    url = "https://www.gov.cn/xinwen/2026zccfh/10/index.htm"
    assert gov.briefing_transcript_url(html, url) == \
        "https://www.gov.cn/zccfh/2026nzccfh/20260914/wzsl/202609/content_7081134.htm"


def test_gov_briefing_numbers_try_zero_padded_forms():
    first = dict(gov.briefing_index_urls("zccfh", 2018, max_n=10))
    assert first[9] == ["https://www.gov.cn/xinwen/2018zccfh/9/index.htm",
                        "https://www.gov.cn/xinwen/2018zccfh/09/index.htm"]
    assert first[10] == ["https://www.gov.cn/xinwen/2018zccfh/10/index.htm"]
    covid = dict(gov.briefing_index_urls("gwylflkjz", max_n=3))
    assert covid[3] == ["https://www.gov.cn/xinwen/gwylflkjz3/index.htm"]


def test_gov_feed_rows_route_to_the_walker():
    assert gov.briefing_series_of("https://www.gov.cn/xinwen/2026zccfh/10/index.htm") == "zccfh"
    assert gov.briefing_series_of("https://www.gov.cn/xinwen/gwylflkjz212/index.htm") == "gwylflkjz"
    assert gov.briefing_series_of("https://www.gov.cn/zhuanti/2026qglhzb/live/0305a.html") == ""
    assert gov.FEEDS["fabu"].get("briefings") is True


def test_gov_online_list_keeps_every_turn_through_nested_divs():
    turns = "".join(f"<li><font>[发言人{i}]</font><div><p>{'谈话内容' * 12}</p></div></li>" for i in range(5))
    html = f'<div class="x"><div class="online_list"><ul>{turns}</ul></div></div><div class="footer">版权</div>'
    body = gov.extract_briefing_body(html)
    assert all(f"[发言人{i}]" in body for i in range(5))
    assert "版权" not in body


def test_gov_early_2018_frame_is_followed_only_inside_the_briefing():
    page = ('<iframe id="ifr_top" src="/2016public/top.htm"></iframe>'
            '<iframe id="ifrmid" src="/xinwen/2018zccfh/01/wz.htm" name="frameName"></iframe>')
    idx = "https://www.gov.cn/xinwen/2018zccfh/01/index.htm"
    assert gov.briefing_frame_url(page, "https://www.gov.cn/xinwen/2018zccfh/01/wzsl.htm", idx) == \
        "https://www.gov.cn/xinwen/2018zccfh/01/wz.htm"
    assert gov.briefing_frame_url('<iframe src="/2016public/top.htm"></iframe>',
                                  "https://www.gov.cn/xinwen/2018zccfh/01/wzsl.htm", idx) == ""


def test_gov_briefing_title_and_date():
    m = gov.briefing_meta(INDEX_2023, "zccfh")
    assert m["date"] == "2023-04-27"
    assert m["title"].startswith("国务院政策例行吹风会介绍") and m["title"].endswith("有关情况")
    old = ("<title>国务院政策例行吹风会(2018年11月9日)_中国政府网</title>"
           "国务院新闻办公室于2018年11月9日（星期五）上午10时举行国务院政策例行吹风会，请国家发展改革委"
           "副秘书长周晓飞介绍中国在优化营商环境方面的政策举措。并答记者问。")
    m = gov.briefing_meta(old, "zccfh")
    assert m == {"title": "国务院政策例行吹风会介绍中国在优化营商环境方面的政策举措", "date": "2018-11-09"}


# ------------------------------------------------------------------------ mofcom

PRESS_LIST = """<div id="分页列表"><ul class="txtList_01">
<li><a href="/xwfbzt/2026/swbzklxxwfbh2026n6y25r/index.html" target="_blank" title="商务部召开例行新闻发布会（2026年6月25日）">x</a></li>
<li><a href="http://www.mofcom.gov.cn/lsxwfbh/art/2023/art_46dc09d5.html" target="_blank" title="商务部召开例行新闻发布会（2018年9月6日）">x</a></li>
<li><a href="/xwfb/lxxwfbh/art/2007/art_2a4e480f.html" target="_blank" title="商务部召开例行新闻发布会（12月13日）">x</a></li>
</ul><div count="489"></div></div>"""


def test_mofcom_press_rows_have_no_date_span_but_still_parse():
    assert mofcom._parse_main_listing(PRESS_LIST)[0] == []     # the trap: zcfb's parser reads 0
    items, total = mofcom.parse_press_listing(PRESS_LIST)
    assert total == 489 and len(items) == 3
    assert items[1]["url"] == "https://www.mofcom.gov.cn/lsxwfbh/art/2023/art_46dc09d5.html"


def test_mofcom_press_date_is_the_title_not_the_repost():
    items, _ = mofcom.parse_press_listing(PRESS_LIST)
    assert [i["date_str"] for i in items] == ["2026-06-25", "2018-09-06", "2007-12-13"]


def test_mofcom_archive_transcript_comes_from_its_iframe():
    page = ('<div class="art-con"><p><div><iframe src="/cms_files/filemanager/xwfbhzhibo/zhibo_923.html">'
            '</iframe></div></p></div>')
    frame = "<html><body><table><tr><td>【高峰】:" + "各位记者朋友，大家下午好。" * 30 + "</td></tr></table></body></html>"
    seen = []
    body = mofcom.press_body(page, fetcher=lambda u: seen.append(u) or frame)
    assert seen == ["https://www.mofcom.gov.cn/cms_files/filemanager/xwfbhzhibo/zhibo_923.html"]
    assert body.startswith("【高峰】:")


def test_mofcom_minisite_transcript_is_the_art_con_table():
    page = ('<div class="art-con"><p><a class="renovate">手动刷新</a></p><div><style>td{}</style><table>'
            + "".join(f"<tr><td><p>【何亚东】:</p><p>{'回答' * 60}</p></td></tr>" for _ in range(3))
            + '</table></div></div><aside>图片集锦</aside>')
    body = mofcom.press_body(page, fetcher=None)
    assert body.count("【何亚东】") == 3 and "手动刷新" not in body and "图片集锦" not in body


# -------------------------------------------------------------------------- ndrc

def test_ndrc_press_paths_and_caps():
    assert ndrc._section_url("wszb", 0) == "https://www.ndrc.gov.cn/xwdt/wszb/index.html"
    assert ndrc._section_url("tz", 2) == "https://www.ndrc.gov.cn/xxgk/zcfb/tz/index_2.html"
    assert ndrc.pages_to_walk("xwfb", 40) == 2          # nightly cap
    assert ndrc.pages_to_walk("xwfb", 40, max_pages=40) == 40   # explicit flag wins
    assert ndrc.pages_to_walk("tz", 7) == 7             # policy sections walk whole, as before


def test_ndrc_wszb_url_residue_and_transcript():
    assert ndrc.wszb_clean_url("https://www.ndrc.gov.cn/xwdt/wszb/cjjjdfbh/?code=&state=123") == \
        "https://www.ndrc.gov.cn/xwdt/wszb/cjjjdfbh/"
    rows = [{"articleTitle": "李超", "articleCon": "各位媒体朋友，大家上午好。<br />第一，……",
             "articleRelTime": "2026-10-20 10:07:06"},
            {"articleTitle": "记者", "articleCon": "", "articleRelTime": ""}]
    assert ndrc.wszb_transcript(rows) == "李超：各位媒体朋友，大家上午好。\n第一，……"


def test_ndrc_news_body_two_class_container():
    html = ('<div class="article_con article_con_title"><p>' + "国家发展改革委召开会议。" * 5
            + '</p></div><div class="attachment">附件</div>')
    assert ndrc._extract_body(html).startswith("国家发展改革委召开会议")


# --------------------------------------------------------------------------- mee

def test_mee_picture_list_template():
    html = ('<li><div class="cjcs_dtxx_list"><strong>27</strong><span>2026-11</span></div><dl>'
            '<dt><a class="cjcx_biaobnan" href="./202611/t20261129_1187711.shtml" target="_blank">'
            '11月例行新闻发布会答问实录</a><span class="cjcx_shijian">2026-11-27</span></dt></dl></li>')
    items = mee._parse_listing(html, "https://www.mee.gov.cn/ywdt/xwfb/index.shtml")
    assert items == [{"url": "https://www.mee.gov.cn/ywdt/xwfb/202611/t20261129_1187711.shtml",
                      "title": "11月例行新闻发布会答问实录", "date_str": "2026-11-27"}]
    assert mee.SECTIONS["xwfb"]["nightly_pages"] == 2


def test_mee_news_article_body():
    html = '<div class="neiright_JPZ_GK_CP clearHtml"><p>' + "生态环境部举行例行新闻发布会。" * 4 + "</p></div>"
    assert mee._extract_body(html).startswith("生态环境部举行例行新闻发布会")


# -------------------------------------------------------------------------- miit

def test_miit_column_rows_normalise_scheme():
    html = ('<li><a href="/xwfb/xwfbh/bxwfbh/art/2026/art_95c0.html" target="_blank">部发布会</a>'
            '<span class="list-time">2026-09-11</span></li>'
            '<li><a href="http://www.miit.gov.cn/xwfb/bldhd/art/2026/art_0c0a.html" target="_blank">通气会</a>'
            '\n <span class="list-time">2026-08-24</span></li><div count="62"></div>')
    items, total = miit.parse_column_unit(html)
    assert total == 62
    assert [i["url"] for i in items] == ["https://www.miit.gov.cn/xwfb/xwfbh/bxwfbh/art/2026/art_95c0.html",
                                         "https://www.miit.gov.cn/xwfb/bldhd/art/2026/art_0c0a.html"]


# ------------------------------------------------------------------------ shared

def test_balanced_div_counts_depth():
    html = '<div class="a"><div>one</div><div>two</div></div><div>three</div>'
    assert balanced_div(html, 0) == "<div>one</div><div>two</div>"
    assert div_text(html, r"\ba\b") == "one\ntwo"


def test_xinhua_channels_added():
    for key in ("local", "comments"):
        assert len(xinhua.SECTIONS[key]["datasource_id"]) == 32
    assert "world" not in xinhua.SECTIONS and "money" not in xinhua.SECTIONS


def test_miit_old_conference_stub_points_at_its_vipchat_frame():
    stub = ('<div class="con_con">2019年4月23日下午，工业和信息化部举办发布会。工业和信息化部网站进行了图文直播，'
            '敬请关注。</div><iframe src="/vipchatfront/home/site/1/227/index.html" width="100%"></iframe>')
    assert miit.vipchat_url(stub) == "https://www.miit.gov.cn/vipchatfront/home/site/1/227/index.html"
    live = ("<body><span>访谈直播</span><span>直播文字实录</span><div>正序 | 倒序</div><div>手动刷新</div>"
            "<div>自动刷新:</div><div>5秒</div><div>10秒</div>"
            + "".join(f"<p>叶定达 : {'发布会现在开始。' * 10} 2019-04-23 14:2{i}</p>" for i in range(3))
            + "</body>")
    text = miit.vipchat_transcript(live)
    assert text.startswith("叶定达 : ") and text.count("叶定达") == 3
