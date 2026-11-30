#!/usr/bin/env python3
"""Assemble the 2017-2022 extension of the fall sample (memo Revision 3).

Input: a directory of sourcing files (one JSON list per batch, produced by hand-checked
web sourcing; every quote was verified as an exact substring of the page at the URL),
plus the hand overrides below. Output: `T3_ext`, `T4` and `T4_excluded` blocks written
into data/purges/fall_sample.json. Systems follow the pre-registered rule of section 1.3,
extended by Revision 3 (new central systems, the resignation rule, the sinecure reading).

    python3 scripts/rnd/purges/build_fall_extension.py --src <dir> [--dry-run]

This script assigns systems from the post TEXT by fixed keyword rules; any person the rules
cannot place, or place twice, is printed and must be resolved in OVERRIDES before writing.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "rnd" / "analysis"))
from geo import CITY_PROVINCE, PROVINCE_CODE  # noqa: E402

SAMPLE = ROOT / "data" / "purges" / "fall_sample.json"

# Short province names as they appear in posts.
PROV_SHORT = {}
for full, code in PROVINCE_CODE.items():
    short = re.sub(r"(省|市|自治区|壮族自治区|回族自治区|维吾尔自治区)$", "", full)
    short = {"广西壮族": "广西", "宁夏回族": "宁夏", "新疆维吾尔": "新疆"}.get(short, short)
    PROV_SHORT[short] = code
CITY_CODE = {c: PROVINCE_CODE[p] for c, p in CITY_PROVINCE.items()}
CITY_SHORT = {re.sub(r"(市|地区|盟|自治州)$", "", c): v for c, v in CITY_CODE.items() if len(c) >= 3}

# Central systems, checked in this order on the post text. Revision 3 adds PROP, NATRES,
# MKTREG, NPC, MASS, SOE_OTHER for posts the pre-registered list did not cover.
CENTRAL = [
    ("MIL", r"军区|军委|解放军|武警|战区|集团军|火箭军|国防部|陆军|海军|空军|兵团"),
    ("DISC", r"中央纪委|国家监委|中央巡视|巡视组|巡视专员"),
    ("FOREIGN", r"外交部|中联部|对外联络部|中央外事"),
    ("POLLEG", r"公安部|最高人民法院|最高人民检察院|司法部|中央政法委|国家安全部"),
    ("SC_ADMIN", r"国务院办公厅|国务院研究室|国务院副秘书长|国家行政学院"),
    ("AGRI", r"农业农村部|农业部|扶贫|乡村振兴|供销合作"),
    ("EMERG", r"安全生产|应急管理|安监"),
    ("INDUSTRY", r"工业和信息化部|国防科技工业"),
    ("FIN", r"银行|证监会|证券监督|银保监|保监|银监|保险|资产管理|信托|金融|中信集团|光大|投资有限责任公司|国开行"),
    ("SOE", r"国资委|国有资产监督|石油|石化|海洋石油|电网|华电|华能|大唐|国家电投|电力投资|神华|国家能源|核工业|能源局|煤炭|中广核"),
    ("TRANSPORT", r"铁路|交通运输部|民航|邮政"),
    ("EDU", r"教育部|科学技术部|科技部|大学|学院"),
    ("PROP", r"中央宣传部|中宣部|网信办|网络安全和信息化|新闻出版|广播电视|广电|电影|文化和旅游部|文化部|旅游局"),
    ("NATRES", r"国土资源部|自然资源部|环境保护部|生态环境部|林业|海洋局"),
    ("MKTREG", r"质量监督检验检疫|质检总局|工商行政管理|食品药品监督|市场监督管理|知识产权"),
    ("MASS", r"科学技术协会|科协|总工会|共青团|妇联"),
    ("NDRC", r"发展和改革委员会|发展改革委|粮食和物资储备|粮食局"),
    ("MOF", r"财政部"),
    ("SOE_OTHER", r"集团|公司"),
]
UF_SINECURE = r"全国政协"
NPC_SINECURE = r"全国人大"

# Hand decisions, each with its reason. Filled after reading every printed ambiguity and
# BEFORE any matching was run (memo Revision 3).
OVERRIDES = {
    "刘彦平": {"system": "DISC", "reason": "纪检监察组组长 stationed at 国家安全部 is a CCDI post; his 国家安全部党委委员 seat is ex officio"},
    "莫建成": {"system": "DISC", "reason": "中央纪委驻财政部纪检组组长 is a CCDI post; the 财政部党组 seat is ex officio"},
    "彭波": {"system": "POLLEG", "reason": "中央防范和处理邪教问题领导小组办公室 (610 office) is POLLEG by the section 1.3 definition"},
    "努尔·白克力": {"system": "SOE", "reason": "the line post he headed was 国家能源局, which section 1.3 places in SOE; "
                                         "the NDRC deputy seat is the ex officio rank of the NEA head"},
    "孙怀山": {"system": "UF", "reason": "a CPPCC career official (全国政协副秘书长 before chairing the 港澳台侨 "
                                "committee), so the CPPCC post is his line post, not a sinecure"},
    "刘新齐": {"system": "PROV:xj", "reason": "新疆生产建设兵团 is a provincial-level unit inside Xinjiang, not a PLA "
                                    "formation; its 司令员 title matched the MIL rule"},
    "刘川生": {"system": "EDU", "reason": "北京师范大学 is a 教育部 university; 北京 in its name is not a Beijing post"},
    "秦光荣": {"system": "PROV:yn", "reason": "retired at the fall (曾任 the NPC committee post, left 2018); retired persons take the last LINE post, 云南省委书记"},
}


def province_of(text):
    hits = set()
    for short, code in PROV_SHORT.items():
        if short in text:
            hits.add(code)
    if not hits:
        for c, code in sorted(CITY_SHORT.items(), key=lambda kv: -len(kv[0])):
            if len(c) >= 2 and c + "市" in text or (len(c) >= 3 and c in text):
                hits.add(code)
                break
    return hits


def central_of(text):
    return [s for s, rx in CENTRAL if re.search(rx, text)]


def assign(post, line_post, fall_year, line_end_year):
    """Return (system, basis) or (None, reason)."""
    text = post or ""
    sinecure = bool(re.search(UF_SINECURE + "|" + NPC_SINECURE, text)) and not re.search(
        r"副委员长|副主席(?!、)|全国政协副主席", text)
    # sinecure rule (Revision 3 reading): the line post decides when the fall is within
    # 3 years of LEAVING it; otherwise the sinecure body (CPPCC -> UF, NPC -> NPC).
    if sinecure and line_post and line_end_year and fall_year - line_end_year <= 3:
        text_for = line_post
        basis = "sinecure rule: line post %s (left %s, fall %s)" % (line_post, line_end_year, fall_year)
    elif sinecure and not line_post:
        return None, "sinecure without a stated line post"
    elif sinecure:
        return ("UF" if re.search(UF_SINECURE, text) else "NPC"), "sinecure held more than 3 years after the line post"
    else:
        text_for = text
        basis = "post at the fall"
    prov = province_of(text_for)
    cen = central_of(text_for)
    if "MIL" in cen:
        return "MIL", basis
    if len(prov) == 1 and not (set(cen) - {"SOE_OTHER", "EDU", "FIN", "POLLEG", "MASS"} and not prov):
        return "PROV:" + prov.pop(), basis
    if len(prov) > 1:
        return None, "several provinces %s" % sorted(prov)
    cen = [c for c in cen if c != "SOE_OTHER"] or cen
    if len(cen) == 1:
        return cen[0], basis
    if not cen:
        return None, "no rule matched"
    return None, "several systems %s" % cen


def year_of(s):
    m = re.search(r"(19|20)\d\d", s or "")
    return int(m.group(0)) if m else None


def load(src):
    rows = []
    for f in sorted(Path(src).glob("out_*.json")):
        if f.name.startswith("out_G"):
            continue
        for r in json.load(open(f, encoding="utf-8")):
            r["_batch"] = f.stem
            rows.append(r)
    return rows


PLENUM_LISTS = {
    "18-7": ("2017-10-14", ["孙政才", "黄兴国", "孙怀山", "吴爱英", "苏树林", "王三运", "项俊波", "王建平",
                            "田修思", "李云峰", "杨崇勇", "莫建成"],
             {"label": "web, not in corpus", "url": "https://www.gov.cn/zhuanti/2017-10/14/content_5231758.htm",
              "quote": "确认中央政治局之前作出的给予孙政才、黄兴国、孙怀山、吴爱英、苏树林、王三运、项俊波、王建平、田修思、李云峰、杨崇勇、莫建成开除党籍处分"}),
    "19-7": ("2022-10-12", ["傅政华", "沈德咏", "张敬华"],
             {"label": "corpus", "doc_id": 900269692,
              "quote": "确认中央政治局之前作出的给予傅政华、沈德咏、张敬华开除党籍处分"}),
}
IN_SAMPLE = {"孙政才", "杨晶", "房峰辉", "张阳"}
# A removal the source states as a resignation is not an action AGAINST the person (Revision 3);
# the fall date then falls back to the expulsion announcement, flagged as a late-bound date.
RESIGNATION_REMOVALS = {"陈国强"}
LIVE_WEB = "web, not in corpus"
SCRATCH = set()   # URLs held in the scratch DB; filled from --scratch-urls


def ev_of(x, fetched="2026-11-30"):
    if not x or not x.get("url"):
        return None
    if x["url"] in SCRATCH:
        lab = "scratch db"
    elif "web.archive.org" in x["url"]:
        lab = "web, not in corpus (Internet Archive copy of ccdi.gov.cn)"
    else:
        lab = LIVE_WEB
    return {"label": lab, "url": x["url"], "quote": x.get("quote"), "date": x.get("date"),
            "verified_by_fetch": fetched}


def build(rows, g_rows):
    t3_add, t4, excluded = [], [], []
    plenum_of = {n: k for k, (_d, ns, _e) in PLENUM_LISTS.items() for n in ns}
    seen = set()
    for r in rows:
        n = r.get("name_cn")
        if not n or n in seen or n in IN_SAMPLE:
            continue
        seen.add(n)
        fa, ex = r.get("first_action") or {}, r.get("expulsion") or {}
        lp = r.get("last_line_post_cn")
        lp_text = lp.get("post") if isinstance(lp, dict) else lp
        end = lp.get("end_year") if isinstance(lp, dict) else year_of(lp)
        if r.get("plenum_fallback"):
            k = plenum_of[n]
            date, basis, dev = PLENUM_LISTS[k][0], "plenum fallback", PLENUM_LISTS[k][2]
        elif n in RESIGNATION_REMOVALS:
            date, basis, dev = ex.get("date"), "expulsion fallback", ev_of(ex)
        else:
            date, basis, dev = fa.get("date"), "first action", ev_of(fa)
        sys_, why = assign(r.get("post_at_fall_cn"), lp_text, year_of(date or "") or 0, end)
        if r.get("system_hint"):
            sys_, why = r["system_hint"], "post at the fall (stated in the batch file; posts recalled)"
        if n in OVERRIDES:
            sys_, why = OVERRIDES[n]["system"], "override: " + OVERRIDES[n]["reason"]
        row = {"name": n, "name_en": r.get("name_en"), "rank": r.get("rank_at_fall"), "post": r.get("post_at_fall_cn"),
               "last_line_post": lp_text, "system": sys_, "system_basis": why, "date": date, "date_basis": basis,
               "date_evidence": dev, "expulsion_evidence": ev_of(ex), "expelled": r.get("expelled"),
               "first_action_kind": fa.get("kind"), "sourcing_notes": r.get("notes"), "added": "rev3",
               "enumeration": "en.wikipedia lists of officials implicated 2012-2017 and 2017-2022 (raw wikitext of "
                              "2026-11-30), plus the 18-7 and 19-7 plenum lists"}
        if sys_ is None or not date:
            excluded.append(dict(row, reason="no system or no date: " + why))
            continue
        if n in plenum_of:
            k = plenum_of[n]
            row.update(tier="T3", plenum=k, plenum_evidence=PLENUM_LISTS[k][2])
            t3_add.append(row)
        elif r.get("expelled") is not True:
            excluded.append(dict(row, reason="not expelled from the Party (T4 is defined by expulsion)"))
        elif not ("2017-01" <= date[:7] <= "2022-12"):
            excluded.append(dict(row, reason="fall outside 2017-01..2022-12"))
        else:
            row["tier"] = "T4"
            t4.append(row)
    for g in g_rows:
        fa = g.get("first_action") or {}
        if not fa.get("date") or fa["date"].startswith("2026-10"):
            continue
        n = g["name_cn"]
        t3_add.append({"name": n, "tier": "T3", "plenum": "20-5", "rank": "", "post": g.get("post_at_fall_cn"),
                       "system": G_SYSTEMS[n][0], "system_basis": G_SYSTEMS[n][1], "date": fa["date"],
                       "date_basis": "first action", "date_evidence": ev_of(fa), "added": "rev3",
                       "sourcing_notes": g.get("notes"), "filled_from_excluded_date_unknown": True})
    return t3_add, t4, excluded


JUDGMENT_CALLS = {
    "马兴瑞": {"decision": "AGRI (unchanged)", "alternative": "PROV:xj (Xinjiang Party secretary to 2025-07)",
            "reason": "the post held at the fall, 中央农村工作领导小组副组长, is not a sinecure under the section 1.3 "
                      "definition (an NPC or CPPCC committee post or a CPPCC seat), so the post decides. Fell 2026-04, "
                      "eligible only at W=6; neither AGRI nor PROV:xj has an event in 2026-05..2026-10, so the "
                      "alternative moves no cell.", "decided": "2026-11-30, Revision 3, before the extended run"},
    "易会满": {"decision": "FIN (unchanged)", "alternative": "UF (CPPCC economic committee)",
            "reason": "sinecure rule read as: the line post decides when the fall is within 3 years of leaving it; "
                      "left the CSRC 2024-02, fell 2025-09 (19 months). Neither FIN nor UF has an event after "
                      "2025-09, so the alternative moves no cell.", "decided": "2026-11-30, Revision 3, before the extended run"},
    "孙绍骋": {"decision": "PROV:nm (unchanged)", "alternative": "NPC (NPC social development committee)",
            "reason": "same reading of the sinecure rule; left Inner Mongolia in 2025, fell 2026-01. Neither PROV nor "
                      "NPC has an event after 2026-01, so the alternative moves no cell.",
            "decided": "2026-11-30, Revision 3, before the extended run"},
}

G_SYSTEMS = {
    "张林": ("MIL", "中央军委后勤保障部原部长 (NPC announcement)"),
    "李伟": ("MIL", "信息支援部队原政治委员 (NPC announcement); not the Jiangxi 李伟"),
    "钟绍军": ("MIL", "removed by the 中央军委办公厅 military congress"),
    "李云泽": ("FIN", "国家金融监督管理总局原党委书记、局长"),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--scratch-urls", help="file of URLs held in the scratch DB (one per line)")
    a = ap.parse_args()
    if a.scratch_urls:
        SCRATCH.update(u.strip() for u in open(a.scratch_urls, encoding="utf-8") if u.strip())
    rows = load(a.src)
    if a.write:
        g = json.load(open(Path(a.src) / "out_G_17dates.json", encoding="utf-8"))
        t3_add, t4, excluded = build(rows, g)
        for r in t3_add:
            for key in ("plenum_evidence", "date_evidence"):
                e = r.get(key)
                if e and e.get("url") in SCRATCH:
                    r[key] = dict(e, label="scratch db")
        sample = json.load(open(SAMPLE, encoding="utf-8"))
        sample["T3"] = [r for r in sample["T3"] if r.get("added") != "rev3"] + t3_add
        filled = {r["name"] for r in t3_add if r.get("filled_from_excluded_date_unknown")}
        sample["excluded_date_unknown"] = [n for n in sample["excluded_date_unknown"] if n not in filled]
        sample["T4"] = t4
        sample["rev3_excluded"] = excluded
        for n, jc in JUDGMENT_CALLS.items():
            if n in sample["T1_T2_systems"]:
                sample["T1_T2_systems"][n]["judgment_call"] = jc
            for r in sample["T3"]:
                if r["name"] == n:
                    r["judgment_call"] = jc
        json.dump(sample, open(SAMPLE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("T3 added %d, T4 %d, excluded %d, still date-unknown %d" % (
            len(t3_add), len(t4), len(excluded), len(sample["excluded_date_unknown"])))
        return 0
    for r in rows:
        fa = r.get("first_action") or {}
        lp = r.get("last_line_post_cn")
        lp_text = lp if isinstance(lp, str) else (lp or {}).get("post") if isinstance(lp, dict) else None
        end = year_of(lp_text) if isinstance(lp, str) else ((lp or {}).get("end_year") if isinstance(lp, dict) else None)
        fy = year_of(fa.get("date") or "")
        sys_, why = assign(r.get("post_at_fall_cn"), lp_text, fy or 0, end)
        o = OVERRIDES.get(r.get("name_cn"))
        if o:
            sys_, why = o["system"], "override: " + o["reason"]
        print("%-6s %-10s %-4s %-10s %-12s %s | %s" % (r["_batch"][4:10], r.get("name_cn"), (r.get("rank_at_fall") or "")[:3],
              fa.get("date"), sys_, (r.get("post_at_fall_cn") or "")[:40], why[:70]))


if __name__ == "__main__":
    sys.exit(main())
