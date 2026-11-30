"""财政部文告 compendium splitter (crawlers/mof_gazette.py), 2026-11-30.

Since 2024 each gazette issue is ONE PDF. The splitter cuts it into one row per
document using the issue's own 目录 as the identifier, and REFUSES the whole issue
(stores nothing) when the split cannot be reconciled with that 目录. These fixtures are
shaped on the real text layers: the 2024-25 layout (full-width digits, 文号 and page
on their own lines, `· N ·` footer + issue-date footer, two-digit page numbers as two
reversed one-digit lines, a 令 listed 令第N号-first) and the 2026 layout (inline
`（财教〔2026〕83 号）.....（2）`, page numbers missing from most 目录 entries, a running
header, article labels printed twice), plus the OCR shapes (title and 文号 on one line,
a 文号 broken across lines, `、` read as `5`).

Run: python3 -m pytest tests/test_mof_gazette_split.py -v
"""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from crawlers import mof_gazette as mg  # noqa: E402

FOOT_ODD = "·\n{n}\n·\n中华人民共和国财政部文告\n"
FOOT_EVEN = "·\n{n}\n·\n２０２５年３月３０日\n"

# --- a 2025-layout issue: cover+目录 page, English CONTENTS page, 3 body pages ---------
P0 = """主办单位：
中华人民共和国财政部办公厅
中华人民共和国财政部文告
２０２５年第３期（总第３３３期）
目　　录
财政部关于印发《清洁能源发展专项资金管理办法》的
通知
财建〔２０２５〕３５号
（３）
……………………………………
自然资源部、财政部关于做好运用地方政府专项债券
支持土地储备有关工作的通知
自然资发〔２０２５〕４５号
（４）
………………………………
财政部、税务总局关于继续实施离岸贸易印花税优惠
政策的通知
财税〔２０２５〕１０号
（５）
……………………………………
"""
P1 = """ＧＡＺＥＴＴＥ　ＯＦ　ＴＨＥ　ＭＩＮＩＳＴＲＹ　ＯＦ　ＦＩＮＡＮＣＥ
ＣＯＮＴＥＮＴＳ
ＣｉｒｃｕｌａｒｏｆｔｈｅＭｉｎｉｓｔｒｙｏｆＦｉｎａｎｃｅｏｎＣｌｅａｎＥｎｅｒｇｙ
（３）
"""
P2 = """财　政　部
关于印发《清洁能源发展专项资金管理办法》的通知
２０２５年３月３日　　财建〔２０２５〕３５号
各省、自治区、直辖市、计划单列市财政厅（局）：
为促进清洁能源开发利用，推进能源清洁低碳转型，我部制定了《清洁能源发展专项资金管理办法》。
第一条　为规范和加强清洁能源发展专项资金管理，制定本办法。
第二条　专项资金实施期限为２０２５～２０２９年，系数为１２５。
""" + FOOT_EVEN.format(n="３")
P3 ="""第三条　本办法自发布之日起施行。
自然资源部　财政部
关于做好运用地方政府专项债券支持土地储备有关
工作的通知
２０２５年３月４日　　自然资发〔２０２５〕４５号
各省、自治区、直辖市自然资源主管部门、财政厅（局）：
为贯彻落实国办发５２号文相关要求，更好支持运用专项债券开展土地储备工作。现就有关事项通知如下。
一、明确发债要求及资金使用主体。
""" + FOOT_EVEN.format(n="４")
P4 = """本通知自发文之日起施行。
财政部　税务总局
关于继续实施离岸贸易印花税优惠政策的通知
２０２５年３月２４日　　财税〔２０２５〕１０号
上海市、江苏省、浙江省财政厅（局）：
为进一步支持自由贸易试验区发展离岸贸易，现就继续实施离岸贸易印花税优惠政策通知如下：
一、对开展离岸转手买卖业务书立的买卖合同，免征印花税。
二、本通知自２０２５年４月１日起执行至２０２７年１２月３１日。
""" + FOOT_ODD.format(n="５")
ISSUE_2025 = [P0, P1, P2, P3, P4]


def test_toc_parses_title_wenhao_page():
    lines, front_last = mg.find_toc(ISSUE_2025)
    entries = mg.parse_toc(lines)
    assert [(e.wenhao, e.page) for e in entries] == [
        ("财建〔2025〕35号", 3), ("自然资发〔2025〕45号", 4), ("财税〔2025〕10号", 5)]
    assert entries[1].title == "自然资源部、财政部关于做好运用地方政府专项债券支持土地储备有关工作的通知"
    assert front_last == 1, "the English CONTENTS page is front matter"


def test_split_count_equals_toc_and_boundaries():
    r = mg.split_issue(ISSUE_2025)
    assert r.ok, r.reason
    assert len(r.docs) == r.toc_count == 3
    d1, d2, d3 = r.docs
    assert d1.body.startswith("财　政　部") and d1.body.rstrip().endswith("第三条　本办法自发布之日起施行。")
    assert d2.body.startswith("自然资源部　财政部") and "本通知自发文之日起施行。" in d2.body
    assert d3.body.startswith("财政部　税务总局")
    # running footers are not document text
    for d in r.docs:
        assert "中华人民共和国财政部文告" not in d.body
        assert "２０２５年３月３０日" not in d.body
    # the document's OWN date, never the issue date (2025-03-30)
    assert [d.date for d in r.docs] == ["2025-03-03", "2025-03-04", "2025-03-24"]
    assert [d.wenhao for d in r.docs] == ["财建〔2025〕35号", "自然资发〔2025〕45号", "财税〔2025〕10号"]
    assert [d.printed_page for d in r.docs] == [3, 4, 5]
    # U+E010 is the Founder text layer's decimal point
    assert "１.２５" in d1.body


def test_refuses_when_a_toc_entry_is_missing_from_the_body():
    """The 目录 lists 3 documents; drop the third from the body -> refuse, store nothing."""
    p4 = P4.split("财政部　税务总局")[0] + "附件略。\n" + FOOT_ODD.format(n="５")
    r = mg.split_issue([P0, P1, P2, P3, p4])
    assert not r.ok
    assert r.reason.startswith("toc_entry_not_found:3")
    assert r.docs == []


def test_refuses_on_page_mismatch():
    """The 目录 says doc 2 starts on page 9; it is found on printed page 4."""
    p0 = P0.replace("（４）", "（９）")
    r = mg.split_issue([p0, P1, P2, P3, P4])
    assert not r.ok
    assert r.reason.startswith("toc_entry_not_found:2") or r.reason.startswith("toc_page_mismatch:2")
    assert r.docs == []


def test_refuses_issue_without_text_layer():
    r = mg.split_issue(["", "\n", ""])
    assert not r.ok and r.reason == "no_text_layer"


def test_title_quoted_in_earlier_document_is_not_a_boundary():
    """Doc 1 cites doc 3's title in 《》; the 文号 confirmation must skip it."""
    p2 = P2.replace("第二条", "根据《财政部税务总局关于继续实施离岸贸易印花税优惠政策的通知》，\n第二条")
    r = mg.split_issue([P0, P1, p2, P3, P4])
    assert r.ok, r.reason
    assert r.docs[2].body.startswith("财政部　税务总局")


# --- 令: 令第N号 printed FIRST in the 目录 and the body; the date is the signature ------
ORDER = [
    """目　　录
中华人民共和国财政部令第１１４号
　财政部关于公布废止和失效的财政规章和规范性
文件目录（第十四批）的决定
（３）
………………………
""",
    """中华人民共和国财政部令
第１１４号
《财政部关于公布废止和失效的财政规章和规范性文件目录（第十四批）的决定》已于２０２３年１２月
２９日经财政部部务会议审议通过，现予公布，自公布之日起施行。
部　长：蓝佛安
２０２４年１月２０日
财政部关于公布废止和失效的财政规章和规范性文件
目录（第十四批）的决定
为了适应依法行政、依法理财的需要，我部对现行财政规章和规范性文件进行了全面清理。
""" + FOOT_ODD.format(n="３") + "\n",
]


def test_order_listed_wenhao_first_and_signed_date():
    r = mg.split_issue(ORDER)
    assert r.ok, r.reason
    (d,) = r.docs
    assert d.wenhao == "中华人民共和国财政部令第114号"
    assert d.body.startswith("中华人民共和国财政部令")
    assert d.date == "2024-01-20", "the minister's signature date, not the 部务会议 date"
    assert "" not in d.body


# --- 2026 layout ---------------------------------------------------------------------
HDR = "{n} \n2026年第6期（总第348期）\n中华人民共和国财政部文告\n"
P26 = [
    """中华人民共和国
财政部文告
""",
    "1 \n" + """目    录
财政部  中国科协关于印发《中央专项彩票公益金支持乡村科普能力提升项目资金
管理办法》的通知
    （财教〔2026〕85 号）.....................................................................
财政部  税务总局
  关于出口业务增值税和消费税政策的公告
    （财政部  税务总局公告2026 年第11 号）....................................（3）
中华人民共和国财政部文告
财政部办公厅                                  2026年第6期（总第348期）
""",
    HDR.format(n=2) + """财政部 中国科协关于印发《中央专项彩票公益金
支持乡村科普能力提升项目资金管理办法》的通知
2026 年6 月3 日  财教〔2026〕85 号
各省、自治区、直辖市财政厅（局）、科协：
第一条
第一条 为规范项目资金管理，制定本办法。
第二十一条
第二十一条
本办法自发布之日起施行。
""",
    HDR.format(n=3) + """财政部 税务总局
关于出口业务增值税和消费税政策的公告
2026 年1 月30 日  财政部 税务总局公告2026 年第11 号
现将出口业务增值税和消费税政策公告如下。
一、纳税人出口货物，适用增值税退（免）税政策的，按本公告规定执行。
二、本公告自2026年1月1日起施行。
特此公告。
""",
]


def test_2026_inline_toc_missing_pages_and_header():
    lines, _ = mg.find_toc(P26)
    entries = mg.parse_toc(lines)
    assert [(e.wenhao, e.page) for e in entries] == [
        ("财教〔2026〕85号", None), ("财政部税务总局公告2026年第11号", 3)]
    r = mg.split_issue(P26)
    assert r.ok, r.reason
    d1, d2 = r.docs
    assert "2026年第6期" not in d1.body and not d1.body.startswith("2")
    # margin label printed twice: keep one
    assert d1.body.count("第一条") == 1 and d1.body.count("第二十一条") == 1
    assert d2.date == "2026-01-30"
    assert d2.wenhao == "财政部税务总局公告2026年第11号"


# --- OCR shapes ----------------------------------------------------------------------
def test_ocr_title_and_wenhao_on_one_line_and_broken_wenhao():
    lines = [
        "财政部办公厅关于征求《行政事业单位内部控制评价办法(征求意见稿)》",
        "意见的函财办会〔2024〕25号⋯ ⋯（7）",
        "财政部、税务总局、住房城乡建设部关于促进房地产市场平稳健康发",
        "展有关税收政策的公告财政部 税务总局 住房城乡建设部公告2024",
        "年第16号⋯⋯（9）",
    ]
    e = mg.parse_toc(lines)
    assert [(x.wenhao, x.page) for x in e] == [
        ("财办会〔2024〕25号", 7), ("财政部税务总局住房城乡建设部公告2024年第16号", 9)]
    assert e[0].title.endswith("意见的函")
    assert e[1].title.endswith("税收政策的公告")


def test_ocr_issuer_misread_found_by_wenhao_and_fuzzy_title():
    """OCR read 、 as `5` in the body and 入 as 人 in the 目录: no exact title, but the
    exact 文号 plus a 0.85+ fuzzy title still pins the boundary."""
    pages = [
        """目 录
财政部、中国人民银行关于储蓄国债(电子式)纳人个人养老金产品
范围有关事宜的通知
财债〔2025〕5号⋯ ⋯（3）
""",
        """中华人民共和国财政部文告
财政部 5 中国人民银行
关于储蓄国债（电子式）纳入
个人养老金产品范围有关事宜的通知
2025年11月13日 财债〔2025〕5号
有关储蓄国债承销团成员，中央国债登记结算有限责任公司：
为支持多层次多支柱养老保险体系发展，现就有关事宜通知如下：
一、本通知所称开办机构，是指符合规定的储蓄国债承销团成员。
•3．
""",
    ]
    r = mg.split_issue(pages)
    assert r.ok, r.reason
    (d,) = r.docs
    assert d.body.startswith("财政部 5 中国人民银行")
    assert d.date == "2025-11-13"


# --- held-document dedup ---------------------------------------------------------------
def _doc(n, title, wenhao, date=""):
    return mg.SplitDoc(n, title, wenhao, date, "day" if date else "none", "x" * 100, None, None)


def test_find_held_wenhao_title_and_conflict():
    rows = [
        (101, "mof", "财政部关于印发《清洁能源发展专项资金管理办法》的通知", "财建［２０２５］３５号", "u1", "2025-03-05"),
        (102, "gov", "关于完全不同事项的通知", "财税〔2025〕10号", "u2", "2025-03-24"),
        (103, "chinatax", "自然资源部 财政部关于做好运用地方政府专项债券支持土地储备有关工作的通知", "", "u3",
         "2025-03-10"),
    ]
    docs = [
        _doc(1, "财政部关于印发《清洁能源发展专项资金管理办法》的通知", "财建〔2025〕35号", "2025-03-03"),
        _doc(2, "自然资源部、财政部关于做好运用地方政府专项债券支持土地储备有关工作的通知", "自然资发〔2025〕45号",
             "2025-03-04"),
        _doc(3, "财政部、税务总局关于继续实施离岸贸易印花税优惠政策的通知", "财税〔2025〕10号", "2025-03-24"),
    ]
    held = mg.find_held(None, docs, rows=rows)
    assert held[1][0][0] == 101 and held[1][0][5].startswith("wenhao+title")
    assert held[2][0][0] == 103 and held[2][0][5] == "title"
    assert held[3][0][5].startswith("wenhao_conflict"), "same 文号, different title: not held"


def test_same_title_new_edition_is_not_held():
    """Measured on the first live run: MOF reissued 《重点生态保护修复治理资金管理办法》
    under one title as 财资环〔2021〕100号, 〔2024〕6号 and 〔2026〕7号, and a title-only
    rule skipped the two new editions as already held."""
    title = "财政部关于印发《重点生态保护修复治理资金管理办法》的通知"
    rows = [(900111701, "mof", title, "财资环〔2021〕100号", "u", "2022-04-11"),
            (5, "mof", title, "", "u5", "2021-12-30")]
    held = mg.find_held(None, [_doc(1, title, "财资环〔2024〕6号", "2024-02-01")], rows=rows)
    hows = sorted(m[5] for m in held[1])
    assert all(h.startswith("title_other_edition") for h in hows), hows


# --- end to end: refused issue stores nothing; rows carry the url fragment -------------
def _db(tmp_path):
    from crawlers.base import init_db
    return init_db(tmp_path / "t.db")


def test_run_split_stores_split_issue_and_nothing_from_refused(tmp_path):
    good = mg.Issue(2025, 3, "财政部文告2025年第三期", "https://x/wg202503/",
                    "https://x/wg202503/202505/P1.pdf", "2025-05-13")
    bad = mg.Issue(2025, 4, "财政部文告2025年第四期", "https://x/wg202504/",
                   "https://x/wg202504/202506/P2.pdf", "2025-06-16")
    tdir = tmp_path / "txt"
    tdir.mkdir()
    (tdir / "2025-03.txt").write_text(
        "".join(f"<<<PAGE {i}>>>\n{p}" for i, p in enumerate(ISSUE_2025)), encoding="utf-8")
    broken = [P0, P1, P2, P3, P4.split("财政部　税务总局")[0]]
    (tdir / "2025-04.txt").write_text(
        "".join(f"<<<PAGE {i}>>>\n{p}" for i, p in enumerate(broken)), encoding="utf-8")
    conn = _db(tmp_path)
    from crawlers.base import store_site
    from crawlers.mof import SITE_CFG
    store_site(conn, "mof", SITE_CFG)
    # a document already held under its own MOF page: skipped, not double-stored
    conn.execute("INSERT INTO documents (id, site_key, title, document_number, url, crawl_timestamp) "
                 "VALUES (7, 'mof', '财政部关于印发《清洁能源发展专项资金管理办法》的通知', "
                 "'财建〔2025〕35号', 'https://www.mof.gov.cn/x/t20250303_1.htm', '2026-01-01')")
    conn.commit()
    s = mg.run_split(conn, [2025], text_dir=tdir, ref=conn, issues=[good, bad])
    assert [k for k, _ in s["refused"]] == ["2025-04"]
    assert len(s["held_mof"]) == 1
    rows = conn.execute("SELECT url, document_number, date_published, relation, classify_main_name "
                        "FROM documents WHERE url LIKE '%#doc=%' ORDER BY url").fetchall()
    assert [r[0] for r in rows] == ["https://x/wg202503/202505/P1.pdf#doc=2",
                                    "https://x/wg202503/202505/P1.pdf#doc=3"]
    assert all("P2.pdf" not in r[0] for r in rows), "a refused issue contributes nothing"
    assert rows[0][2] == "2025-03-04"
    assert rows[0][3].startswith("issue=2025-03;doc=2;of=3;issue_date=2025-03-30;")
    assert rows[0][4] == "财政文告"
    # idempotent: a second run stores nothing new
    s2 = mg.run_split(conn, [2025], text_dir=tdir, ref=conn, issues=[good])
    assert s2["stored"] == 0 and s2["already_in_db"] == 2
