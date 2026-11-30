#!/usr/bin/env python3
"""Tie status of every pair in a claims batch's `ties`, in an old vs a new officials.db.

verify_claims.py checks quotes against documents.db; it does not read officials.db.
This is the officials.db side: for each (a, b) in `ties` (a "b" of "李强 / 李希 / ..."
is split) plus the EXTRA pairs below, it prints the `overlaps` rows in both files and
marks CHANGED where they differ. Both files are opened read-only.

    python3 scripts/rnd/claims/tie_status.py OLD.db NEW.db data/claims/chen-jining-2026.json

Written 2026-11-30 for the officials.db rebuild (open-post rule + 7 added officials).
"""
import json
import re
import sqlite3
import sys

data = json.load(open(sys.argv[3], encoding="utf-8"))
dbs = {"old": sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True),
       "new": sqlite3.connect(f"file:{sys.argv[2]}?mode=ro", uri=True)}
# which officials.db row each name means (birth year disambiguates the two 陈杰 in the new DB)
PIN = {"陈杰 (Shanghai)": ("陈杰", 1969), "李政 (Shanghai)": ("李政", 1970)}


def ids(c, name):
    n, b = PIN.get(name, (name, None))
    q = "select id from officials where name_cn=?" + (" and birth_year=?" if b else "")
    return [r[0] for r in c.execute(q, (n, b) if b else (n,))]


def overlaps(c, a, b):
    ia, ib = ids(c, a), ids(c, b)
    if not ia or not ib:
        return None
    rows = c.execute(f"""select organization, overlap_start_year, overlap_end_year, overlap_months from overlaps
        where (official_a in ({','.join(map(str, ia))}) and official_b in ({','.join(map(str, ib))}))
           or (official_b in ({','.join(map(str, ia))}) and official_a in ({','.join(map(str, ib))}))
        order by overlap_start_year""").fetchall()
    return rows


def recs(c, name):
    i = ids(c, name)
    return c.execute(f"select count(*) from career_records where official_id in ({','.join(map(str, i))})").fetchone()[0] if i else None


def fmt(r):
    if r is None:
        return "NOT IN DB"
    if not r:
        return "no overlap"
    return "; ".join(f"{o} {s}-{e} ({m}m)" for o, s, e, m in r)


pairs = []
for t in data["ties"]:
    bs = [x.strip() for x in re.split(r"\s*/\s*", t["b"])]
    for b in bs:
        pairs.append((t["a"], b, t.get("body")))
extra = [("陈吉宁", "魏小东"), ("陈吉宁", "戴彬彬"), ("陈吉宁", "夏林茂"), ("陈吉宁", "陈宇剑"), ("陈吉宁", "胡海峰"),
         ("陈吉宁", "何立峰"), ("陈吉宁", "李干杰"), ("蔡奇", "何立峰"), ("黄坤明", "何立峰"), ("何立峰", "王小洪"),
         ("何立峰", "陈希"), ("龚正", "朱忠明"), ("李强", "朱忠明"), ("朱忠明", "李政"), ("朱忠明", "陈杰 (Shanghai)"),
         ("蔡奇", "魏小东"), ("魏小东", "夏林茂"), ("戴彬彬", "夏林茂"), ("李干杰", "陈吉宁"), ("李干杰", "胡和平")]
seen = set()
for a, b, body in pairs + [(a, b, "(extra)") for a, b in extra]:
    if b in ("any", "") or (a, b) in seen:
        continue
    seen.add((a, b))
    o, n = overlaps(dbs["old"], a, b), overlaps(dbs["new"], a, b)
    flag = "CHANGED" if fmt(o) != fmt(n) else "same"
    print(f"{flag:7s} {a} - {b} [{body}]\n    old: {fmt(o)}\n    new: {fmt(n)}")
for name in ["何立峰", "李干杰", "朱忠明", "李政 (Shanghai)", "陈杰 (Shanghai)", "魏小东", "戴彬彬", "胡海峰", "夏林茂", "陈宇剑"]:
    print("records", name, recs(dbs["old"], name), "->", recs(dbs["new"], name))
