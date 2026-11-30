"""The contamination detector and write guard of repair_finmedia_bodies.py.

Fixtures are reduced from saved pages on the droplet (2026-11-29): a tmtpost
article followed by the 快讯 ticker and the licence footer, a yicai article
opened by the share pop-up's instruction and followed by the related rail, and
a chinanews article whose closing paragraph the body_cut end marker left as an
unclosed <p>. The case that must never be touched is a clean article whose
stored body already is what the current extractor returns.
"""
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rnd" / "backfill"))
import repair_finmedia_bodies as R  # noqa: E402
from crawlers.finmedia import SITES, cut_html, site_body  # noqa: E402

P1 = ("国家广播电视总局近期部署开展新一轮微短剧低俗化同质化专项治理工作，治理期自11月1日起"
      "至12月底，为期两个月。")
P2 = ("这是今年以来监管部门第三次针对微短剧行业开展专项整治行动，相关平台须在规定期限内"
      "完成自查整改并报送情况。")
P3 = "何亚东说，中方敦促美方纠正错误做法，回到通过对话协商解决问题的正确轨道上来。(完)"
RAIL = ["央行今日开展2630亿元隔夜逆回购操作，期限为一天", "黄金概念大面积高开，深中华A一字涨停走强"]
FOOT = ("违法和不良信息：010-53519786 举报邮箱：jubao@tmtpost.com 涉企侵权举报须知 "
        "历史虚无主义举报：lishixuwu@tmtpost.com 网上有害信息举报专区")


def _page(inner):
    pad = "<!-- " + "x" * 2100 + " -->"          # saved pages are never tiny
    return f"<html><head><title>t</title></head><body>{pad}{inner}</body></html>"


def tmtpost_page():
    return _page(f"<nav>首页</nav><article class='a'><p>{P1}</p><p>{P2}</p></article>"
                 + "".join(f"<p>{r}</p>" for r in RAIL) + f"<p>{FOOT}</p>")


def yicai_page():
    return _page(
        "<div class='share'><p>打开微信，点击底部的“发现”，</p>"
        "<p>使用“扫一扫”即可将网页分享至朋友圈。</p></div>"
        f"<div class='m-txt'><p>{P1}</p><p>{P2}</p></div>"
        "<div id=\"jb_report\">举报</div>"
        + "".join(f"<div class='common'><h2>h</h2><p>{r}</p></div>" for r in RAIL))


def chinanews_page():
    return _page(f"<!--正文start--><div class='left_zw'><p>{P1}</p><p>{P2}</p>"
                 f"<p>{P3}<div class=\"adEditor\">【编辑:何颖】</div></div><!--正文end-->"
                 "<div>经济新闻精选：</div>" + "".join(f"<p>{r}</p>" for r in RAIL))


# ------------------------------------------------------------ true positives

def test_tmtpost_ticker_and_footer_are_detected_and_removed():
    html, cfg = tmtpost_page(), SITES["tmtpost"]
    old = "\n".join([P1, P2] + RAIL + [FOOT])           # what the uncut extractor stored
    assert R.signature_hits("tmtpost", old)
    res = R.judge("tmtpost", old, html, cfg)
    assert res["status"] == "improve"
    assert res["new"] == "\n".join([P1, P2])
    assert res["tail"] == RAIL + [FOOT] and res["head"] == []
    assert not R.signature_hits("tmtpost", res["new"])


def test_yicai_share_head_and_rail_tail_are_removed():
    html, cfg = yicai_page(), SITES["yicai"]
    old = "\n".join(["打开微信，点击底部的“发现”，", "使用“扫一扫”即可将网页分享至朋友圈。",
                     P1, P2] + RAIL)
    res = R.judge("yicai", old, html, cfg)
    assert res["status"] == "improve"
    assert res["new"].startswith(P1) and res["new"].endswith(P2)
    assert len(res["head"]) == 2 and res["tail"] == RAIL


def test_a_rail_copy_of_an_article_sentence_is_not_counted_as_a_loss():
    """yicai's rail repeats a sentence of the article it sits under."""
    html = yicai_page().replace(f"<p>{RAIL[0]}</p>", f"<p>{P2}</p>")
    old = "\n".join([P1, P2, P2, RAIL[1]])
    res = R.judge("yicai", old, html, SITES["yicai"])
    assert res["status"] == "improve" and res["new"] == "\n".join([P1, P2])


def test_a_one_sentence_flash_is_kept_below_the_crawl_floor():
    flash = "高通美股盘前跌逾9%。公司第四季度营收为103.22亿美元，同比下降8.4%。"
    html = yicai_page().replace(f"<p>{P1}</p><p>{P2}</p>", f"<p>{flash}</p>")
    old = "\n".join(["打开微信，点击底部的“发现”，", flash] + RAIL)
    res = R.judge("yicai", old, html, SITES["yicai"])
    assert res["status"] == "improve_short" and res["new"] == flash


# ------------------------------------------------------------ chinanews <p>

def test_cut_html_closes_a_trailing_unclosed_paragraph():
    body = site_body(chinanews_page(), SITES["chinanews"])
    assert body.endswith(P3), body[-60:]
    assert "【编辑" not in body and RAIL[0] not in body


def test_a_row_that_lost_its_closing_paragraph_is_restored():
    old = "\n".join([P1, P2])                    # stored before the </p> fix
    res = R.judge("chinanews", old, chinanews_page(), SITES["chinanews"])
    assert res["status"] == "restore" and res["new"].endswith(P3)


def test_a_line_cut_inside_a_flattened_paragraph_is_located():
    """The uncut extractor ran the last paragraph on into the editor line."""
    old = "\n".join([P1, P2, P3 + " 【编辑:何颖】", "经济新闻精选："] + RAIL)
    res = R.judge("chinanews", old, chinanews_page(), SITES["chinanews"])
    assert res["status"] == "improve"
    assert res["tail"][0].strip() == "【编辑:何颖】"


# ------------------------------------------------------------ must not touch

def test_a_clean_article_is_never_touched():
    html, cfg = tmtpost_page(), SITES["tmtpost"]
    stored = site_body(html, cfg)                # already what the crawler stores
    assert R.foreign_lines(stored, html, cfg) == []
    assert not R.signature_hits("tmtpost", stored)
    res = R.judge("tmtpost", stored, html, cfg)
    assert res["status"] == "clean" and res["new"] is None


def test_an_unknown_template_is_clean_not_emptied():
    html = _page(f"<div><p>{P1}</p><p>{P2}</p></div>")    # no <article>: cut returns page
    cfg = SITES["tmtpost"]
    assert cut_html(html, cfg) is html
    res = R.judge("tmtpost", "\n".join([P1, P2]), html, cfg)
    assert res["status"] == "clean"


def test_dropping_text_printed_inside_the_container_is_refused():
    """The old body held a container line the current extractor does not keep."""
    inside = "容器之内却不在段落标签里的一行正文文字，而且足够长到可以入选。"
    html = _page(f"<article><p>{P1}</p><div>{inside}</div></article>"
                 + "".join(f"<p>{r}</p>" for r in RAIL))
    old = "\n".join([P1, inside] + RAIL)
    res = R.judge("tmtpost", old, html, SITES["tmtpost"])
    assert res["status"] == "would_lose_article_text"


def test_an_edited_page_is_not_contiguous():
    html = tmtpost_page()
    old = "\n".join(["与现在页面不同的旧版导语，后来被编辑删去了，篇幅足够长。", P2] + RAIL + [FOOT])
    res = R.judge("tmtpost", old, html, SITES["tmtpost"])
    assert res["status"] in ("not_contiguous", "would_lose_article_text")
    assert res["new"] is None


def test_the_nightly_window():
    at = lambda h, m: datetime(2026, 11, 29, h, m, tzinfo=timezone.utc)  # noqa: E731
    assert not R.in_nightly_window(at(5, 29))
    assert R.in_nightly_window(at(5, 30)) and R.in_nightly_window(at(14, 59))
    assert not R.in_nightly_window(at(15, 0))


# ------------------------------------------------------------ apply / revert

def test_apply_then_revert_round_trips(tmp_path):
    (tmp_path / "raw_html" / "tmtpost").mkdir(parents=True)
    (tmp_path / "raw_html" / "tmtpost" / "1.html").write_text(tmtpost_page(), encoding="utf-8")
    (tmp_path / "raw_html" / "tmtpost" / "2.html").write_text(tmtpost_page(), encoding="utf-8")
    db = tmp_path / "d.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE documents (id INTEGER PRIMARY KEY, site_key TEXT, url TEXT, "
                 "body_text_cn TEXT, raw_html_path TEXT)")
    dirty = "\n".join([P1, P2] + RAIL + [FOOT])
    clean = site_body(tmtpost_page(), SITES["tmtpost"])
    conn.executemany("INSERT INTO documents VALUES (?,?,?,?,?)", [
        (1, "tmtpost", "u1", dirty, "raw_html/tmtpost/1.html"),
        (2, "tmtpost", "u2", clean, "raw_html/tmtpost/2.html"),
        (3, "tmtpost", "u3", dirty, "raw_html/tmtpost/missing.html"),   # dangling pointer
    ])
    conn.commit()
    conn.close()
    res = R.run(db, tmp_path, apply=True, sites=["tmtpost"], fetch=False)
    assert res["written"] == 1 and res["skipped"] == 0
    t = res["tally"]["tmtpost"]
    assert t["clean"] == 1 and t["no_html"] == 1 and t["detected_by_signature"] == 1
    conn = sqlite3.connect(db)
    got = dict(conn.execute("SELECT id, body_text_cn FROM documents"))
    assert got[1] == "\n".join([P1, P2]) and got[2] == clean and got[3] == dirty
    assert conn.execute("SELECT COUNT(*) FROM finmedia_body_repairs").fetchone()[0] == 1
    conn.close()
    assert R.revert(db) == 0
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT body_text_cn FROM documents WHERE id=1").fetchone()[0] == dirty
    conn.close()
