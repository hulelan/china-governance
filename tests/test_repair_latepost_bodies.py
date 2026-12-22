"""The cut, the write guard and the audit of repair_latepost_bodies.py.

Fixtures are reduced from a saved 163.com page (id 900389631, 2026-12-22): the
stored body was article text + 特别声明 + Notice + the 阅读下一篇 rail and
the comment script. The case that must never be touched is a body without the
full statement marker; one with the bare word 特别声明 is not a cut point.
"""
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rnd" / "backfill"))
import repair_latepost_bodies as R  # noqa: E402

ARTICLE = ("做好大脑，只解决了三成的问题。" * 20)
TAIL = "题图来源：受访者供图"
STATEMENT = "特别声明：以上内容(如有图片或视频亦包括在内)为自媒体平台“网易号”用户上传并发布。"
NOTICE = "Notice: The content above (including the pictures and videos if any) is uploaded."
CHROME = ("\n" + STATEMENT + "\n" + NOTICE + "\n/阅读下一篇/\n 返回网易首页\n "
          "下载网易新闻客户端\n 相关推荐\n 热点推荐\n var isShowComments = true;\n"
          " Tie.init(config, function(data) {});\n")
GOOD = ARTICLE + "\n" + TAIL + CHROME


def _db(tmp_path):
    db = tmp_path / "d.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE documents (id INTEGER PRIMARY KEY, site_key TEXT, "
                 "body_text_cn TEXT)")
    conn.executemany("INSERT INTO documents VALUES (?,?,?)", [
        (1, "latepost", GOOD),
        (2, "latepost", ARTICLE + "\n" + TAIL),               # already clean
        (3, "latepost", ARTICLE + "\n一份特别声明也说明不了什么"),  # bare word, not marker
        (4, "other", GOOD),                                  # not this site
        (5, "latepost", "短正文。" + CHROME),                  # statement but nothing to keep
    ])
    conn.commit()
    conn.close()
    return db


def test_cut_keeps_the_article_and_drops_only_page_text():
    assert R.cut_body(GOOD) == ARTICLE + "\n" + TAIL
    assert R.classify(GOOD) == "cut"
    assert R.classify(ARTICLE + "\n" + TAIL) == "clean"
    assert R.classify(ARTICLE + "\n一份特别声明也说明不了什么") == "clean"


def test_a_cut_that_would_lose_the_ending_or_leave_chrome_is_refused():
    short = "短正文。" + CHROME
    assert R.cut_body(short) is None and R.classify(short) == "refused"
    no_notice = ARTICLE + "\n" + STATEMENT
    assert R.cut_body(no_notice) is None
    leftover = ARTICLE + "\n 下载网易新闻客户端\n" + STATEMENT + "\n" + NOTICE
    assert R.cut_body(leftover) is None


def test_the_nightly_window():
    at = lambda h, m: datetime(2026, 12, 22, h, m, tzinfo=timezone.utc)  # noqa: E731
    assert not R.in_nightly_window(at(5, 29))
    assert R.in_nightly_window(at(5, 30)) and R.in_nightly_window(at(14, 59))
    assert not R.in_nightly_window(at(15, 0))


def test_apply_writes_once_then_reverts(tmp_path):
    db = _db(tmp_path)
    tally, stats = R.run(db, apply=True)
    assert tally == {"rows": 4, "clean": 2, "cut": 1, "refused": 1, "written": 1,
                     "changed_since_scan": 0, "skipped": 0}
    conn = sqlite3.connect(db)
    got = dict(conn.execute("SELECT id, body_text_cn FROM documents WHERE site_key='latepost'"))
    assert got[1] == ARTICLE + "\n" + TAIL
    assert got[2] == ARTICLE + "\n" + TAIL
    assert "特别声明" in got[3]
    assert conn.execute("SELECT COUNT(*) FROM latepost_body_repairs").fetchone()[0] == 1
    assert conn.execute("SELECT new_len < old_len FROM latepost_body_repairs").fetchone()[0] == 1
    conn.close()

    tally, _ = R.run(db, apply=True)                  # idempotent: nothing left to cut
    assert tally["written"] == 0 and tally["clean"] == 3 and tally["cut"] == 0

    assert R.revert(db) == 0
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT body_text_cn FROM documents WHERE id=1").fetchone()[0] == GOOD
    assert conn.execute("SELECT COUNT(*) FROM latepost_body_repairs "
                        "WHERE reverted_at IS NOT NULL").fetchone()[0] == 1
    conn.close()


def test_a_row_changed_since_the_scan_is_not_clobbered(tmp_path):
    db = _db(tmp_path)
    tally, _ = R.run(db, apply=True)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE documents SET body_text_cn='changed' WHERE id=1")
    conn.commit()
    conn.close()
    assert R.revert(db) == 0
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT body_text_cn FROM documents WHERE id=1").fetchone()[0] == "changed"
    conn.close()
