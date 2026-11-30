"""Baike disambiguation: the override table, shell detection, and the capture importer.

Found 2026-11-30: 196 of the 2,155 stored Baike pages were DISAMBIGUATION lists (no bio),
each parsing to 0 career records (何立峰, 李干杰, 夏林茂), and the bare /item/<name> URL
returned the singer for 张杰 and 黎明. Run: python3 -m pytest tests/test_baike_overrides.py
"""
import csv
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "rnd" / "officials"))

from crawlers.baike import (disambiguation_entries, is_disambiguation_shell,  # noqa: E402
                            load_overrides, pick_cc_lemma)
from compute_overlaps import page_freshness  # noqa: E402

# the shape of the stored 何立峰 page (2026-04-06): links, no data-tag="paragraph"
SHELL = (
    '<a class="contentItemChild_YEeSr" href="/item/%E4%BD%95%E7%AB%8B%E5%B3%B0/6450914?fromModule=disambiguation"'
    ' target="_blank"><span class="contentItemChildIcon_FeUhc"></span><span class="contentItemChildText_GKB7r">'
    '中共二十届中央政治局委员，国务院副总理、党组成员，中央财办主任</span></a>'
    '<a class="contentItemChild_YEeSr" href="/item/%E4%BD%95%E7%AB%8B%E5%B3%B0/64841235?fromModule=disambiguation"'
    ' target="_blank"><span class="contentItemChildIcon_FeUhc"></span><span class="contentItemChildText_GKB7r">'
    '云南省玉溪市元江哈尼族彝族傣族自治县公安局党委委员、副局长</span></a>')


def test_override_table_is_keyed_by_name_and_birth_year():
    ov = load_overrides()
    assert ov[("陈杰", 1965)].endswith("/3890094")        # the 20th-CC alternate: the seed's 陈杰
    assert ov[("陈杰", 1969)].endswith("/9674406")        # the Shanghai vice mayor: a different man
    assert ov[("张杰", 1958)].endswith("/836561") and ov[("黎明", 1927)].endswith("/768452")  # not the singers
    with open(ROOT / "data" / "officials" / "baike_overrides.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len({(r["name_cn"], r["birth_year"]) for r in rows}) == len(rows)
    assert all(r["in_seed"] in ("yes", "no") and r["reason"] for r in rows)


def test_a_disambiguation_shell_is_not_a_bio():
    assert is_disambiguation_shell(SHELL)
    assert not is_disambiguation_shell('<div data-tag="paragraph">2023- 国务院副总理</div>' + SHELL)
    entries = disambiguation_entries(SHELL)
    assert [lid for lid, _ in entries] == ["6450914", "64841235"]
    assert pick_cc_lemma(entries) == "6450914"


def test_pick_refuses_rather_than_guesses():
    assert pick_cc_lemma([("1", "无产阶级革命家、中央顾问委员会原常委"), ("2", "商丘师范学院副院长")]) is None
    assert pick_cc_lemma([("1", "第九届中央委员"), ("2", "第十届中央候补委员")]) is None
    assert pick_cc_lemma([]) is None


def test_capture_import_rebuilds_the_name_key_and_adds_a_second_chen_jie(tmp_path):
    import add_from_capture as afc
    db = tmp_path / "o.db"
    c = sqlite3.connect(db)
    c.executescript("""
        CREATE TABLE officials (id INTEGER PRIMARY KEY AUTOINCREMENT, name_en TEXT, name_cn TEXT UNIQUE,
            birth_year INTEGER, home_province TEXT, cc_congresses TEXT, is_politburo INTEGER DEFAULT 0,
            is_psc INTEGER DEFAULT 0, baike_url TEXT, baike_html TEXT, baike_career_text TEXT,
            crawl_status TEXT DEFAULT 'pending', crawl_timestamp TEXT, parse_status TEXT DEFAULT 'pending');
        CREATE TABLE career_records (id INTEGER PRIMARY KEY AUTOINCREMENT, official_id INTEGER NOT NULL,
            position TEXT, organization TEXT, province TEXT, admin_level TEXT, start_year INTEGER,
            start_month INTEGER, end_year INTEGER, end_month INTEGER, raw_text TEXT,
            FOREIGN KEY (official_id) REFERENCES officials(id));
        INSERT INTO officials (id, name_cn, birth_year) VALUES (2113, '陈杰', 1965);
    """)
    assert afc.ensure_name_birth_key(c)
    assert "officials(id)" in c.execute("SELECT sql FROM sqlite_master WHERE name='career_records'").fetchone()[0]
    c.execute("INSERT INTO officials (name_cn, birth_year) VALUES ('陈杰', 1969)")     # was a UNIQUE violation
    assert c.execute("SELECT COUNT(*) FROM officials WHERE name_cn='陈杰'").fetchone()[0] == 2
    assert not afc.ensure_name_birth_key(c)                                           # idempotent


def test_capture_page_round_trips_through_the_readers(tmp_path):
    import add_from_capture as afc
    cap = tmp_path / "c.txt"
    cap.write_text("# note line, ignored\n\n### 陈杰\nhttps://baike.baidu.com/item/%E9%99%88%E6%9D%B0/9674406\n"
                   "TITLE 陈杰（上海市委常委）_百度百科\nSUMMARY 陈杰，男，1969年4月出生\nLATEST_REF 2026-10-16\n"
                   "2020-2023年，上海市宝山区委书记\n2025-，上海市委常委，市人民政府副市长\n"
                   "2026年4月16日，上海市人民政府决定：免去陈杰同志的…职务。\n", encoding="utf-8")
    [p] = afc.read_capture(cap)
    assert p["name"] == "陈杰" and p["latest_ref"] == "2026-10-16" and len(p["lines"]) == 3
    html = afc.reduced_html(p, "2026-11-30 15:00:00")
    assert html.startswith("<!-- REDUCED page") and page_freshness(html) == 2026 * 12 + 10
    assert afc.career_text(p).split("\n")[:2] == ["2020-2023年，上海市宝山区委书记", "2025-，上海市委常委，市人民政府副市长"]
