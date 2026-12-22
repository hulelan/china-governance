"""LatePost's 163.com page chrome must not land in body_text_cn.

Reduced from a saved page (id 900389631, 2026-12-22): inside the same
post_body container NetEase prints a post_statement div (the 特别声明 and its
English Notice), then the 阅读下一篇/相关推荐 rail and the comment widget's
<script>. The extractor's end markers missed all of that, so 476 stored bodies
ended in site text. The class marker is the cut; the statement text is the
backstop if the class is ever renamed.
"""
from crawlers.latepost import (
    NOTICE_MARKER, STATEMENT_MARKER, _extract_article,
)

ARTICLE_P1 = ("做好大脑，只解决了三成的问题。在旁人眼里，王若宸曾三次弃掉手中的好牌，"
              "但每一次他都在更早的时候看到了下一件事。")
ARTICLE_P2 = ("他离开 OpenAI 一个月后回国创业，方向是让机器人真正走进物理世界。")
ENDING = "题图来源：受访者供图"
STATEMENT = (STATEMENT_MARKER + "(如有图片或视频亦包括在内)为自媒体平台“网易号”用户上传"
             "并发布，本平台仅提供信息存储服务。")
NOTICE = (NOTICE_MARKER + " (including the pictures and videos if any) is uploaded and "
          "posted by a user of NetEase Hao, a social media platform that only provides "
          "information storage services.")
RAIL = ("阅读下一篇", "相关推荐", "热点推荐", "返回网易首页", "下载网易新闻客户端")
SCRIPT = ("var isShowComments = true, tieChannel = \"\"; Tie.init(config, "
          "function(data) {});")


def _page(statement_class="post_statement"):
    """A page shaped like the 163.com template, clipped to the parts that matter."""
    return (
        '<html><head>'
        '<meta property="og:title" content="对话王若宸：创业公司才能做成物理 AI">'
        '<meta property="article:published_time" content="2026-12-13T21:00:00+08:00">'
        '</head><body><div class="post_body">'
        f'<p>{ARTICLE_P1}</p><p>{ARTICLE_P2}</p><p>{ENDING}</p>\n'
        f'<div class="{statement_class}">\n'
        f'<p>{STATEMENT}</p>\n<p>{NOTICE}</p>\n'
        '</div>\n<!-- tie -->\n'
        f'<script>{SCRIPT}</script>\n'
        '<div class="post_recommends">' + ''.join(f'<p>{x}</p>' for x in RAIL) + '</div>'
        '</div></body></html>'
    )


def test_body_ends_with_the_article_not_netease_page_chrome():
    body = _extract_article(_page())["body_text_cn"]
    assert body.startswith(ARTICLE_P1)
    assert body.endswith(ENDING)
    assert STATEMENT_MARKER not in body
    assert NOTICE_MARKER not in body
    assert "相关推荐" not in body and "Tie.init" not in body


def test_statement_text_is_the_backstop_when_the_class_is_renamed():
    """The HTML marker is a template detail; the statement text is the content."""
    body = _extract_article(_page("statement"))["body_text_cn"]
    assert body.startswith(ARTICLE_P1) and body.endswith(ENDING)
    assert STATEMENT_MARKER not in body


def test_an_article_mentioning_the_words_is_not_cut():
    """The full boilerplate string, not the bare term, is what opens the chrome."""
    html = _page().replace(
        ARTICLE_P2,
        ARTICLE_P2 + "一份特别声明可以有很多种写法，但平台自己加的这一整句才是页面壳。",
    )
    body = _extract_article(html)["body_text_cn"]
    assert "一份特别声明可以有很多种写法" in body
    assert body.endswith(ENDING)


def test_the_title_and_date_still_extract_after_the_cut():
    meta = _extract_article(_page())
    assert meta["title"] == "对话王若宸：创业公司才能做成物理 AI"
    assert meta["date_published"].startswith("2026-12-13")
