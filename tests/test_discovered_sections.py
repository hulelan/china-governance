"""Sections added 2026-11-30 from the section-discovery top 20: pure parsers, no network.

Each test pins the trap the section's probe hit (docs/working/section-triage-2026-11.md):

  csrc      稽查执法 / 新闻发布会 articles have no 发布日期 label, so the zcfgk body
            extractor returned page chrome (the probe read 4 characters).
  chinatax  manuscriptList pages print http:// absolute hrefs and a [date] span; the
            column landing prints relative hrefs and <span class="time">.
  samr      行政处罚决定 is its own jpaas column (ColId 17b480e9…).
  govcms    ncha ships its recordset ENTITY-ESCAPED (and col1961 single-quotes hrefs);
            mct zwgk's id="Zoom" is the attachment list, not the body.
  moj/mwr/ncha  dead configured paths were replaced, not kept beside the live ones.
  npc_flcaw the draft-law comment record comes from a JSON API, comment counts in relation.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crawlers import chinatax, csrc, govcms, npc_flcaw, samr  # noqa: E402

# -------------------------------------------------------------------------- csrc

CSRC_LIST = """<ul class="list">
<li>
    <a href="/csrc/c100200/c7666836/content.shtml" target="_blank"  >中国证监会严肃查处*ST卓然严重财务造假案件</a>
    <span class="date">2026-09-11</span>
</li>
<li>
    <a href="/csrc/c100200/c7666837/content.shtml" target="_blank"  >证监会对安某编造传播涉中公教育虚假信息立案调查</a>
    <span class="date">2026-07-07</span>
</li>
</ul>
<a href="/csrc/c100025/c1003151/content.shtml">联系我们</a>
<script>createPageHTML('page_div',19, 1,'common_list','shtml',340);</script>"""

CSRC_ARTICLE = """<div class="content"><h2>中国证监会严肃查处*ST卓然严重财务造假案件</h2>
<div class="info"><p class="fl">日期：2026-09-11     来源：证监会</p>
<p class="fr m-hide changeSize" id="changeSize">【字号：<span>大</span><span>中</span><span class="on">小</span>】</p></div>
<div class="detail-news">
<p>&ensp;&ensp;&ensp; 近日，我会对上市公司上海卓然工程技术股份有限公司（简称*ST卓然）涉嫌定期报告等财务数据存在虚假记载作出行政处罚事先告知。<br>
<br>
&ensp;&ensp;&ensp; 经查，*ST卓然相关年度存在虚增利润等行为，严重违反证券法律法规。<br>
</p>
  <div  id="files" style="display: none"></div>
</div></div><div class="footpc">主办单位：中国证券监督管理委员会</div>"""


def test_csrc_column_rows_dates_and_page_count():
    rows, pages = csrc._parse_column(CSRC_LIST)
    assert pages == 19
    assert [r["date"] for r in rows] == ["2026-09-11", "2026-07-07"]
    # https, and the footer's 联系我们 content.shtml (no date span) is not a row
    assert rows[0]["url"] == "https://www.csrc.gov.cn/csrc/c100200/c7666836/content.shtml"
    assert len(rows) == 2


def test_csrc_column_urls():
    assert csrc._column_url("c100200", 1).endswith("/csrc/c100200/common_list.shtml")
    assert csrc._column_url("c100200", 3).endswith("/csrc/c100200/common_list_3.shtml")
    assert csrc._column_url("c100200", 1).startswith("https://")


def test_csrc_column_body_reads_detail_news_not_chrome():
    body = csrc._column_body_of(CSRC_ARTICLE)
    assert body.startswith("近日，我会对上市公司")
    assert "经查" in body
    for chrome in ("字号", "主办单位", "日期："):
        assert chrome not in body
    # the zcfgk extractor anchors on 发布日期, which this template does not print
    assert "发布日期" not in CSRC_ARTICLE


def test_csrc_dead_column_not_configured():
    # 证监会要闻 common_list stops at 2021-12-10
    assert "c100028" not in {col for col, _ in csrc.SECTIONS.values()}
    assert csrc.SECTIONS["jczf"][0] == "c100200"


# ---------------------------------------------------------------------- chinatax

CT_LANDING = """<li>
  <a href="/chinatax/n810219/c102025/c5252650/content.html" title="x">
    湖南省湘西土家族苗族自治州税务部门联合公安机关依法查处案件
  </a>
  <span class="time">
    2026-09-28
  </span>
</li>"""

CT_MANUSCRIPT = """<li> <a href="http://www.chinatax.gov.cn/chinatax/n810219/c102025/c5252649/content.html" target="_blank">内外勾连设骗局 虚开骗税终落网</a>
  <span>[2026-09-28]</span> </li>
<li> <a href="http://www.chinatax.gov.cn/chinatax/n810219/c102025/c5252649/content.html" target="_blank">内外勾连设骗局 虚开骗税终落网</a>
  <span>[2026-09-28]</span> </li>
<div>共58页</div>"""


def test_chinatax_landing_row_relative_href_and_time_span():
    rows, pages = chinatax._parse_news_list(CT_LANDING)
    assert pages == 1
    assert rows == [{"url": "https://www.chinatax.gov.cn/chinatax/n810219/c102025/c5252650/content.html",
                     "title": "湖南省湘西土家族苗族自治州税务部门联合公安机关依法查处案件",
                     "date": "2026-09-28"}]


def test_chinatax_manuscript_list_http_absolute_normalized_and_deduped():
    rows, pages = chinatax._parse_news_list(CT_MANUSCRIPT)
    assert pages == 58
    assert len(rows) == 1
    assert rows[0]["url"].startswith("https://www.chinatax.gov.cn/chinatax/")


def test_chinatax_news_list_url_and_channels():
    u = chinatax._news_list_url("c102025", "税案通报", 3)
    assert u.startswith("https://www.chinatax.gov.cn/chinatax/manuscriptList/c102025?")
    assert "page=3" in u and "_pageSize=20" in u
    assert {c for c, _ in chinatax.NEWS_CHANNELS.values()} == {"c102025", "n1865308"}


# -------------------------------------------------------------------------- samr

def test_samr_penalty_decisions_column():
    sec = samr.SECTIONS["xzcfjd"]
    assert sec["page_id"] == "17b480e9786f4327b56375c311795bf3"
    assert sec["referer"] == "/zw/xzcfjd/index.html"


# ------------------------------------------------------------------------ govcms

NCHA_ESCAPED = ("<script type=\"text/xml\"><datastore><recordset>&lt;record&gt;&lt;![CDATA[ "
                "&lt;a title=&quot;x&quot; href=&quot;/art/2023/3/24/art_2407_198.html&quot; "
                "target=&quot;_blank&quot;&gt;国家文物局关于印发《革命文物主题陈列展览导则（试行）》的通知&lt;/a&gt;"
                "]]&gt;&lt;/record&gt;</recordset></datastore></script>")

NCHA_SINGLE_QUOTED = ("<record><![CDATA[ <td><a class=\"wenwulm\" "
                      "href='/art/2026/9/1/art_1961_204629.html' title='解读' target=\"_blank\">"
                      "《考古出土（出水）文物移交管理办法（试行）》解读</a></td> ]]></record>")


def test_govcms_lists_entity_escaped_recordset():
    rows = govcms._list_articles(NCHA_ESCAPED, "http://www.ncha.gov.cn/col/col2407/index.html")
    assert [r["url"] for r in rows] == ["http://www.ncha.gov.cn/art/2023/3/24/art_2407_198.html"]
    assert rows[0]["date"] == "2023-03-24"


def test_govcms_lists_single_quoted_hrefs():
    rows = govcms._list_articles(NCHA_SINGLE_QUOTED, "http://www.ncha.gov.cn/col/col1961/index.html")
    assert [r["url"] for r in rows] == ["http://www.ncha.gov.cn/art/2026/9/1/art_1961_204629.html"]


def test_govcms_retry_never_changes_a_page_that_parsed():
    # a page with one ordinary row AND escaped text: the raw parse wins, unchanged
    page = ('<a href="/zw/zcjd/202611/t20261118_2153016.html">《办法》解读</a>' + NCHA_ESCAPED)
    url = "http://www.mwr.gov.cn/zw/zcjd/"
    assert govcms._list_articles(page, url) == govcms._list_articles_raw(page, url)
    assert len(govcms._list_articles(page, url)) == 1


MCT_ARTICLE = """<div class="gsj_htmlcon_bot">
<div style="text-align: justify;"><font> 为贯彻落实《中华人民共和国行政处罚法》等法律法规，我部对《文化市场综合行政执法管理办法》部分内容进行了修订，现向社会公开征求意见。</font></div>
<div style="text-align: justify;"><font> 意见反馈截至2026年12月25日。特此公告。</font></div>
<div class="nyb_fj" id="Zoom"> <b>附件：</b> <li><span><a href="./P1.docx">修订征求意见稿.docx</a></span></li></div>
</div>"""


def test_govcms_mct_body_is_the_container_around_zoom():
    body = govcms._extract_body(MCT_ARTICLE)
    assert body.startswith("为贯彻落实")
    assert "意见反馈截至" in body


MWR_STATUTE = """<div class="content"><div class="gknb_content"> <P style="MARGIN-BOTTOM: 1em" align=center>（2001年10月25日中华人民共和国国务院令第320号公布）</P>
 <P style="MARGIN-BOTTOM: 1em"> 第一条 为了加强长江河道采砂管理，维护长江河势稳定，保障防洪和通航安全，制定本条例。</P>
 <P style="MARGIN-BOTTOM: 1em"> 第二条 在长江宜宾以下干流河道内从事开采砂石及其管理活动的，应当遵守本条例。</P>
</div></div>"""


def test_govcms_mwr_uppercase_p_statute_body():
    body = govcms._extract_body(MWR_STATUTE)
    assert "第一条 为了加强长江河道采砂管理" in body and "第二条" in body


MFA_OLD_TREATY = """<div class="news-title"><h1>亚洲基础设施投资银行协定</h1></div>
<div class="news-main" id="News_Body_Txt_A"> <P style="FONT-FAMILY: arial; FONT-SIZE: 14px"> 本协定签署国一致同意：</P>
<P style="FONT-FAMILY: arial; FONT-SIZE: 14px"> 考虑到在全球化背景下，区域合作在推动亚洲经济体持续增长及经济和社会发展方面具有重要意义；</P>
<P style="FONT-FAMILY: arial; FONT-SIZE: 14px"> 认识到基础设施发展在推动区域互联互通和一体化方面具有重要意义，也有助于推进亚洲经济增长和社会发展；</P>
<P style="FONT-FAMILY: arial; FONT-SIZE: 14px">第一章 宗旨、职能和成员资格</P></div>"""


def test_govcms_mfa_pre2019_uppercase_body():
    body = govcms._extract_body(MFA_OLD_TREATY)
    assert body.startswith("本协定签署国一致同意") and "第一章" in body


def test_govcms_dead_paths_replaced():
    moj = govcms.SITES["moj"]
    assert not any("flfggzxzfg" in s for s in moj["sections"])   # JS redirect to a search app
    assert "/flfggz/flfggzbmgz/" in moj["sections"]
    assert moj["base_url"].startswith("https://")
    mwr = govcms.SITES["mwr"]["sections"]
    assert "/zw/zcfg/xzfg/" not in mwr and "/zw/slzx/slyw/" not in mwr
    assert "/zw/zcfg/xzfghfgxwj/" in mwr and "/xw/slyw/" in mwr
    ncha = govcms.SITES["ncha"]["sections"]
    assert not any(c in s for s in ncha for c in ("col2318", "col2096"))
    assert "/col/col1961/index.html" in ncha


def test_govcms_new_sections_configured():
    want = {
        "mem": "/fw/xzzfgs/", "safe": "/safe/zcfgjd/index.html", "mara": "/gk/nyncbgzk/",
        "sasac": "/n2588025/n2588119/index.html", "npc_dbgz": "/c2/c184/c722/",
        "mfa": "/web/ziliao_674904/tytj_674911/tyfg_674913/",
        "mct": "https://zwgk.mct.gov.cn/zfxxgkml/503/507/index_3081.html",
    }
    for site, sec in want.items():
        assert sec in govcms.SITES[site]["sections"], site


# --------------------------------------------------------------------- npc_flcaw

def test_flcaw_row_record_carries_the_comment_record():
    row = {"flxxmc": "企业破产法（修订草案二次审议稿）征求意见", "gzyj": "1442", "gzrs": "389",
           "ksrq": "2026-08-28 00:00:00", "jsrq": "2026-09-26 23:59:59",
           "flxxId": "ff8081819ff541ea01a03d7b3d7e4871"}
    expl = {"casmmc": "关于《中华人民共和国企业破产法（修订草案）》修改情况的汇报",
            "casmnr": "<p style=\"text-indent: 2em;\"><span>常委会第十七次会议对企业破产法修订草案进行了初次审议。</span></p>"
                      "<p><span>宪法和法律委员会&nbsp;听取意见。</span></p>"}
    rec = npc_flcaw.row_record(row, expl)
    assert rec["url"] == "http://www.npc.gov.cn/flcaw/userIndex.html?lid=ff8081819ff541ea01a03d7b3d7e4871"
    assert rec["date_published"] == "2026-08-28"
    assert rec["relation"] == ("flcaw=ff8081819ff541ea01a03d7b3d7e4871;window=2026-08-28..2026-09-26;"
                               "comments=1442;commenters=389")
    assert rec["body_text_cn"].split("\n") == [
        "关于《中华人民共和国企业破产法（修订草案）》修改情况的汇报",
        "常委会第十七次会议对企业破产法修订草案进行了初次审议。",
        "宪法和法律委员会 听取意见。"]
    assert rec["classify_main_name"] == "法律草案征求意见"


def test_flcaw_missing_explanation_gives_empty_body_not_a_crash():
    row = {"flxxmc": "刑法修正案（七）（草案）", "ksrq": "2008-08-29 00:00:00", "jsrq": None, "flxxId": "x"}
    rec = npc_flcaw.row_record(row, {"casmnr": None, "casmmc": None})
    assert rec["body_text_cn"] == "" and rec["date_published"] == "2008-08-29"


def test_flcaw_is_scheduled():
    sync = (ROOT / "scripts" / "daily_sync.sh").read_text(encoding="utf-8")
    assert "python3 -m crawlers.npc_flcaw" in sync
