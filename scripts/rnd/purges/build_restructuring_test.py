#!/usr/bin/env python3
"""Did big falls precede a restructuring of the fallen official's OWN system?

The pre-registered design is section 1 of docs/research/purges-and-restructuring.md.
Inputs (all in data/purges/):

  officials.json              T1 (副国级+) and T2 (CMC members): fall dates from `events`
  fall_sample.json            T3 (CC expellees) dates, and every person's system
  institutional_changes.json  S1 comprehensive plans (tagged here from their corpus text)
                              and S2 targeted changes (hand-listed with evidence)

What it does, in order:

  1. fetches every cited document (read-only, over ssh or from a local DB) and the
     officials.db career texts, and requires every quote to be an exact substring
     (corpus: title or body_text_cn; officials.db: baike_career_text). Exit 1 on a miss.
  2. tags each S1 plan to the systems it restructures: a sentence of the plan text
     holding a system keyword and a structural verb (the keywords live in the JSON),
     and writes those derived events back into institutional_changes.json.
  3. runs the matching test for W = 6, 12, 24 months, forward and reverse, with three
     nulls (Poisson-binomial, common shift, system permutation) and a cluster
     bootstrap, over the pre-registered subsets, and writes
     data/purges/restructuring_results.json.

    python3 scripts/rnd/purges/build_restructuring_test.py --ssh root@104.236.88.45
    python3 scripts/rnd/purges/build_restructuring_test.py --db documents.db --officials-db officials.db
    python3 -m pytest tests/test_restructuring_matching.py

The matching functions take plain month indices and are pure, so the test exercises
the same code the run uses.
"""
import argparse
import json
import random
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
D = ROOT / "data" / "purges"
OFFICIALS, SAMPLE, CHANGES = D / "officials.json", D / "fall_sample.json", D / "institutional_changes.json"
RESULTS = D / "restructuring_results.json"

FIRST_ACTIONS = {"investigation_announced", "removed_from_post", "expelled", "demoted", "suspended"}
WINDOWS = (6, 12, 24)
SPAN_START = "2012-11"           # placebo span starts at the 18th Party Congress
SEED = 20261130
N_PERM = 10000
N_BOOT = 10000


# ---------------------------------------------------------------- month arithmetic

def m(s):
    """'YYYY-MM[-DD]' -> month index."""
    return int(s[:4]) * 12 + int(s[5:7]) - 1


def label(mi):
    return "%04d-%02d" % (mi // 12, mi % 12 + 1)


# ---------------------------------------------------------------- matching (pure)

def forward_hits(t, w, event_months):
    """Event months in (t, t + w]. The fall month itself is ambiguous and excluded."""
    return [e for e in event_months if t < e <= t + w]


def reverse_hits(t, w, event_months):
    """Event months in [t - w, t)."""
    return [e for e in event_months if t - w <= e < t]


def base_rate(event_months, w, start, end, direction="forward"):
    """Share of placebo months m in [start, end] with an event in the window from m."""
    if end < start:
        return None
    f = forward_hits if direction == "forward" else reverse_hits
    months = range(start, end + 1)
    return sum(1 for x in months if f(x, w, event_months)) / len(months)


def poisson_binomial_sf(ps, k):
    """P(X >= k) for X a sum of independent Bernoulli(p_i)."""
    dist = [1.0]
    for p in ps:
        nxt = [0.0] * (len(dist) + 1)
        for i, v in enumerate(dist):
            nxt[i] += v * (1 - p)
            nxt[i + 1] += v * p
        dist = nxt
    return sum(dist[k:]) if k <= len(dist) - 1 else 0.0


def run_window(persons, events_by_system, w, as_of, start, direction="forward", rng=None,
               n_perm=N_PERM, n_boot=N_BOOT):
    """One window. persons: [{name, t, system, cluster}]. Returns the result dict.

    Eligibility is the FORWARD censoring rule (t + w <= as_of) in both directions, so the
    forward and reverse counts are made on the same people.
    """
    rng = rng or random.Random(SEED)
    elig = [p for p in persons if p["t"] + w <= as_of]
    end = as_of - w
    f = forward_hits if direction == "forward" else reverse_hits
    br_end = end if direction == "forward" else as_of
    cache = {}

    def b(sys_):
        if sys_ not in cache:
            cache[sys_] = base_rate(events_by_system.get(sys_, []), w, start, br_end, direction)
        return cache[sys_]

    def h_of(ts, systems):
        return sum(1 for t, s in zip(ts, systems) if f(t, w, events_by_system.get(s, [])))

    n = len(elig)
    if n == 0:
        return {"window": w, "direction": direction, "n": 0}
    ts = [p["t"] for p in elig]
    ss = [p["system"] for p in elig]
    H = h_of(ts, ss)
    ps = [b(s) for s in ss]
    E = sum(ps)
    rows = [{"name": p["name"], "fall": label(p["t"]), "system": p["system"], "base_rate": round(b(p["system"]), 3),
             "matched": [label(e) for e in f(p["t"], w, events_by_system.get(p["system"], []))]} for p in elig]

    # Null 2: common circular shift over the placebo span (all shifts enumerated).
    L = end - start + 1
    shift_h = []
    for k in range(L):
        sh = [start + ((t - start + k) % L) for t in ts]
        shift_h.append(h_of(sh, ss))
    p_shift = sum(1 for x in shift_h if x >= H) / L

    # Null 3: permute systems across the eligible persons (hit matrix precomputed).
    uniq = sorted(set(ss))
    hm = [{u: bool(f(t, w, events_by_system.get(u, []))) for u in uniq} for t in ts]
    ge = 0
    perm = ss[:]
    for _ in range(n_perm):
        rng.shuffle(perm)
        if sum(1 for i, u in enumerate(perm) if hm[i][u]) >= H:
            ge += 1
    p_perm = ge / n_perm

    # Cluster bootstrap over fall months for the per-person excess.
    clusters = {}
    for p, pb in zip(elig, ps):
        hit = 1 if f(p["t"], w, events_by_system.get(p["system"], [])) else 0
        clusters.setdefault(p["cluster"], []).append((hit, pb))
    keys = list(clusters)
    boots = []
    for _ in range(n_boot):
        hs = es = cnt = 0
        for _k in range(len(keys)):
            for hit, pb in clusters[keys[rng.randrange(len(keys))]]:
                hs += hit
                es += pb
                cnt += 1
        boots.append((hs - es) / cnt)
    boots.sort()
    lo, hi = boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]
    return {"window": w, "direction": direction, "n": n, "hits": H, "expected": round(E, 2),
            "excess_per_person": round((H - E) / n, 3), "ci95": [round(lo, 3), round(hi, 3)],
            "ratio": round(H / E, 2) if E else None,
            "p_poisson_binomial": round(poisson_binomial_sf(ps, H), 4),
            "p_common_shift": round(p_shift, 4), "p_system_permutation": round(p_perm, 4),
            "n_clusters": len(keys), "persons": rows}


# ---------------------------------------------------------------- inputs

def t1_t2_persons(officials, systems):
    out = []
    for p in officials["persons"]:
        ds = [e["date"] for e in p["events"] if e["action"] in FIRST_ACTIONS and e.get("date")]
        if not ds:
            continue
        first = min(ds)
        tier = "T2" if p["tier"] == "CMC member" else "T1"
        out.append({"name": p["name_cn"], "tier": tier, "date": first, "t": m(first),
                    "system": systems[p["name_cn"]]["system"], "date_basis": "officials.json event",
                    "flag_pre_congress": "removed_before_18th_congress" in p.get("flags", [])})
    return out


def t3_persons(sample):
    return [{"name": r["name"], "tier": "T3", "date": r["date"], "t": m(r["date"]), "system": r["system"],
             "date_basis": r.get("date_basis", r["date_evidence"]["label"]), "flag_pre_congress": False}
            for r in sample["T3"]]


SENT_SPLIT = re.compile(r"(?<=[。；;\n])")
# Revision 2026-11-30 (before any result): keyword and verb must share a CLAUSE, not just a
# sentence, because sentence level tagged 2023 UF and POLLEG from the preamble.
CLAUSE_SPLIT = re.compile(r"(?<=[，：:])")


def tag_plans(changes, docs):
    """Derive (plan x system) events from plan texts. Returns the list of derived events."""
    verbs = changes["structural_verbs"]
    kw = changes["system_keywords"]
    out = []
    for plan in changes["plans"]:
        found = {}
        for did in plan["doc_ids"]:
            body = (docs.get(str(did)) or {}).get("body") or ""
            for sent in SENT_SPLIT.split(body):
                for clause in CLAUSE_SPLIT.split(sent):
                    s = clause.strip()
                    if not s:
                        continue
                    if changes["prov_keyword"] in s and "PROV" not in found:
                        found["PROV"] = (did, s)
                    if not any(v in s for v in verbs):
                        continue
                    for sys_, words in kw.items():
                        if sys_ not in found and any(k in s for k in words):
                            found[sys_] = (did, s)
        for sys_, (did, s) in sorted(found.items()):
            out.append({"id": "%s/%s" % (plan["id"], sys_), "date": plan["date"], "systems": [sys_],
                        "source": "S1", "change": plan["name"],
                        "evidence": [{"label": "corpus", "doc_id": did, "quote": s[:300]}],
                        "date_basis": "plan publication month"})
    return out


def walk(node, lab):
    if isinstance(node, dict):
        if node.get("label") == lab:
            yield node
        for v in node.values():
            yield from walk(v, lab)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v, lab)


_FETCH = r'''
import json, sqlite3, sys
ids, names = %s, %s
c = sqlite3.connect("file:documents.db?mode=ro", uri=True)
out = {"docs": {}, "baike": {}}
for k in range(0, len(ids), 400):
    ch = ids[k:k + 400]
    for r in c.execute("SELECT id, title, body_text_cn, date_published, site_key FROM documents WHERE id IN (%%s)"
                       %% ",".join("?" * len(ch)), ch):
        out["docs"][str(r[0])] = {"title": r[1], "body": r[2], "date": r[3], "site": r[4]}
o = sqlite3.connect("file:officials.db?mode=ro", uri=True)
for n in names:
    r = o.execute("SELECT baike_career_text FROM officials WHERE name_cn=?", (n,)).fetchone()
    out["baike"][n] = (r[0] if r else "") or ""
sys.stdout.write(json.dumps(out, ensure_ascii=False))
'''


def fetch(a, ids, names):
    if a.ssh:
        p = subprocess.run(["ssh", a.ssh, "cd %s && .venv/bin/python3 -" % a.remote_dir],
                           input=(_FETCH % (json.dumps(sorted(ids)), json.dumps(sorted(names), ensure_ascii=False))).encode(),
                           capture_output=True)
        if p.returncode != 0:
            sys.exit("remote fetch failed:\n" + p.stderr.decode()[-2000:])
        return json.loads(p.stdout.decode())
    c = sqlite3.connect("file:%s?mode=ro" % a.db, uri=True)
    out = {"docs": {}, "baike": {}}
    for i in ids:
        r = c.execute("SELECT id, title, body_text_cn, date_published, site_key FROM documents WHERE id=?", (i,)).fetchone()
        if r:
            out["docs"][str(r[0])] = {"title": r[1], "body": r[2], "date": r[3], "site": r[4]}
    o = sqlite3.connect("file:%s?mode=ro" % a.officials_db, uri=True)
    for n in names:
        r = o.execute("SELECT baike_career_text FROM officials WHERE name_cn=?", (n,)).fetchone()
        out["baike"][n] = (r[0] if r else "") or ""
    return out


def verify(node, docs, baike_by_name=None):
    """Stamp `verified` on corpus (and officials.db) evidence; return failures."""
    fails = []
    for ev in walk(node, "corpus"):
        d = docs.get(str(ev.get("doc_id")))
        q = ev.get("quote") or ""
        ok = bool(d and q and (q in (d.get("body") or "") or q in (d.get("title") or "")))
        ev["verified"] = ok
        if ok:
            ev["doc_date"] = (d.get("date") or "")[:10]
            ev["site"] = d.get("site")
        else:
            fails.append(("corpus", ev.get("doc_id"), q))
    if baike_by_name is not None:
        for name, ev in baike_by_name:
            ok = bool(ev.get("quote")) and ev["quote"] in baike_by_name_text(name)
            ev["verified"] = ok
            if not ok:
                fails.append(("officials.db", name, ev.get("quote")))
    return fails


_BAIKE = {}


def baike_by_name_text(n):
    return _BAIKE.get(n, "")


# ---------------------------------------------------------------- main

def events_index(events, corpus_only=False, s2_only=False):
    idx = {}
    for e in events:
        if s2_only and e.get("source") == "S1":
            continue
        if corpus_only and not any(v.get("label") == "corpus" and v.get("verified") for v in e["evidence"]):
            continue
        for s in e["systems"]:
            idx.setdefault(s, []).append(m(e["date"]))
    return {k: sorted(v) for k, v in idx.items()}


def expand_prov(events_by_system, persons):
    """PROV events apply to every province: copy them under each PROV:<code> present."""
    out = dict(events_by_system)
    prov = events_by_system.get("PROV", [])
    for p in persons:
        if p["system"].startswith("PROV:"):
            out[p["system"]] = sorted(set(prov) | set(events_by_system.get(p["system"], [])))
    return out


def exploratory(persons, all_events, as_of, start):
    """Diagnostics added AFTER the pre-registered run (memo Revision 2). Not pre-registered."""
    full = expand_prov(events_index(all_events), persons)
    s2 = expand_prov(events_index(all_events, s2_only=True), persons)
    no2018 = expand_prov(events_index([e for e in all_events if not e["id"].startswith("plan-2018")]), persons)
    t1 = [p for p in persons if p["tier"] == "T1"]
    out = {}

    def brief(r):
        return {k: r[k] for k in ("n", "hits", "expected", "excess_per_person", "ci95", "p_poisson_binomial",
                                  "p_common_shift", "p_system_permutation")}

    for w in (12, 24):
        out["T1_S2_only_%d" % w] = brief(run_window(t1, s2, w, as_of, start, rng=random.Random(SEED)))
        out["T1_without_2018_plan_%d" % w] = brief(run_window(t1, no2018, w, as_of, start, rng=random.Random(SEED)))
        out["T1_year_clusters_%d" % w] = brief(run_window([dict(p, cluster=p["date"][:4]) for p in t1], full, w,
                                                          as_of, start, rng=random.Random(SEED)))
        mil = [p for p in persons if p["system"] == "MIL" and not p["date"].startswith("2025-10")]
        out["MIL_without_2025_10_cluster_%d" % w] = brief(run_window(mil, full, w, as_of, start, rng=random.Random(SEED)))
        out["T2_T3_%d" % w] = brief(run_window([p for p in persons if p["tier"] != "T1"], full, w, as_of, start,
                                               rng=random.Random(SEED)))
        # tier contrast: permute the T1 label among eligible persons, statistic = difference in mean (hit - base)
        el = [p for p in persons if p["t"] + w <= as_of]
        rows = [(1 if forward_hits(p["t"], w, full.get(p["system"], [])) else 0,
                 base_rate(full.get(p["system"], []), w, start, as_of - w)) for p in el]
        lab0 = [p["tier"] == "T1" for p in el]

        def diff(lab):
            a = [h - b for (h, b), l in zip(rows, lab) if l]
            c = [h - b for (h, b), l in zip(rows, lab) if not l]
            return sum(a) / len(a) - sum(c) / len(c)
        obs, rng, lab, ge = diff(lab0), random.Random(SEED), lab0[:], 0
        for _ in range(N_PERM):
            rng.shuffle(lab)
            ge += diff(lab) >= obs
        out["tier_contrast_%d" % w] = {"n": len(el), "n_T1": sum(lab0), "diff_excess_T1_minus_rest": round(obs, 3),
                                       "p_one_sided_label_permutation": round(ge / N_PERM, 4)}
    r = run_window(t1, full, 24, as_of, start, rng=random.Random(SEED), n_perm=200, n_boot=200)
    loo = {}
    for row in r["persons"]:
        rr = run_window([q for q in t1 if q["name"] != row["name"]], full, 24, as_of, start,
                        rng=random.Random(SEED), n_perm=200, n_boot=200)
        loo[row["name"]] = {"hits": rr["hits"], "expected": rr["expected"],
                            "p_poisson_binomial": rr["p_poisson_binomial"]}
    out["T1_leave_one_out_24"] = loo
    eps = {}
    for row in r["persons"]:
        if row["matched"]:
            eps.setdefault("%s first match %s" % (row["system"], row["matched"][0]), []).append(row["name"])
    out["T1_episodes_24"] = eps
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ssh")
    ap.add_argument("--remote-dir", default="/root/china-governance")
    ap.add_argument("--db")
    ap.add_argument("--officials-db")
    ap.add_argument("--as-of", default=None, help="YYYY-MM; default fall_sample meta.as_of")
    ap.add_argument("--events-only", action="store_true",
                    help="verify quotes and write the derived plan events; do not run the test")
    a = ap.parse_args()
    if bool(a.ssh) == bool(a.db):
        ap.error("give exactly one of --ssh or --db")

    officials = json.load(open(OFFICIALS, encoding="utf-8"))
    sample = json.load(open(SAMPLE, encoding="utf-8"))
    changes = json.load(open(CHANGES, encoding="utf-8"))
    as_of = m(a.as_of or sample["meta"]["as_of"])
    start = m(SPAN_START)

    ids = {ev["doc_id"] for ev in walk(changes, "corpus")} | {ev["doc_id"] for ev in walk(sample, "corpus")}
    for plan in changes["plans"]:
        ids |= set(plan["doc_ids"])
    baike_items = [(r["name"], r["date_evidence"]) for r in sample["T3"] if r["date_evidence"]["label"] == "officials.db"]
    data = fetch(a, ids, {n for n, _ in baike_items})
    docs = data["docs"]
    _BAIKE.update(data["baike"])

    changes["derived_plan_events"] = tag_plans(changes, docs)
    for e in changes["targeted"]:
        e["source"] = "S2"
    fails = verify(changes, docs) + verify({"T3": sample["T3"]}, docs, baike_items)
    print("quotes checked: %d corpus, %d officials.db; failures: %d" % (
        sum(1 for _ in walk(changes, "corpus")) + sum(1 for _ in walk(sample, "corpus")), len(baike_items), len(fails)))
    for f in fails:
        print("  FAIL", f)
    if fails:
        print("NOT WRITTEN")
        return 1

    if a.events_only:
        json.dump(changes, open(CHANGES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump(sample, open(SAMPLE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        for e in changes["derived_plan_events"]:
            print("  S1", e["id"], e["date"], e["evidence"][0]["quote"][:90])
        print("wrote", CHANGES, "(events only; test not run)")
        return 0
    persons = t1_t2_persons(officials, sample["T1_T2_systems"]) + t3_persons(sample)
    for p in persons:
        p["cluster"] = label(p["t"])
    all_events = changes["derived_plan_events"] + changes["targeted"]

    def ev(**kw):
        return expand_prov(events_index(all_events, **kw), persons)

    full, corpus_only, s2 = ev(), ev(corpus_only=True), ev(s2_only=True)
    subsets = {
        "all": (lambda p: True, full),
        "all_excl_bo": (lambda p: not p["flag_pre_congress"], full),
        "all_excl_fallback_dates": (lambda p: p["date_basis"] != "plenum fallback", full),
        "T1": (lambda p: p["tier"] == "T1", full),
        "T1_T2": (lambda p: p["tier"] in ("T1", "T2"), full),
        "T3": (lambda p: p["tier"] == "T3", full),
        "MIL": (lambda p: p["system"] == "MIL", full),
        "PROV": (lambda p: p["system"].startswith("PROV:"), full),
        "other_central": (lambda p: p["system"] != "MIL" and not p["system"].startswith("PROV:"), full),
        "all_S2_events_only": (lambda p: True, s2),
        "all_corpus_events_only": (lambda p: True, corpus_only),
    }
    results = {}
    for name, (keep, evs) in subsets.items():
        ps = [p for p in persons if keep(p)]
        results[name] = {}
        for w in WINDOWS:
            for direction in ("forward", "reverse"):
                r = run_window(ps, evs, w, as_of, start, direction, rng=random.Random(SEED))
                results[name]["%s_%d" % (direction, w)] = r
    # Forward against reverse on the same people: discordant pairs.
    for name in results:
        for w in WINDOWS:
            fw, rv = results[name].get("forward_%d" % w), results[name].get("reverse_%d" % w)
            if not fw or not fw.get("n"):
                continue
            fset = {r["name"] for r in fw["persons"] if r["matched"]}
            rset = {r["name"] for r in rv["persons"] if r["matched"]}
            only_f, only_r = len(fset - rset), len(rset - fset)
            k, nd = only_f, only_f + only_r
            # two-sided exact sign test
            from math import comb
            p = min(1.0, 2 * sum(comb(nd, i) for i in range(0, min(k, nd - k) + 1)) / 2 ** nd) if nd else 1.0
            results[name]["forward_vs_reverse_%d" % w] = {"forward_only": only_f, "reverse_only": only_r,
                                                          "both": len(fset & rset), "p_sign_two_sided": round(p, 4)}

    expl = exploratory(persons, all_events, as_of, start)
    out = {"as_of": label(as_of), "span_start": SPAN_START, "seed": SEED, "n_perm": N_PERM, "n_boot": N_BOOT,
           "n_persons": len(persons), "persons": [{k: p[k] for k in ("name", "tier", "date", "system", "date_basis")}
                                                  for p in persons],
           "events_by_system": {k: [label(x) for x in v] for k, v in sorted(full.items()) if not k.startswith("PROV:")},
           "results": results, "exploratory_not_preregistered": expl}
    json.dump(out, open(RESULTS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(changes, open(CHANGES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(sample, open(SAMPLE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("events by system:", {k: len(v) for k, v in out["events_by_system"].items()})
    print("%-24s %-10s %4s %4s %6s %7s %-15s %6s %6s %6s" % ("subset", "window", "n", "H", "E", "excess", "ci95", "p_pb", "p_shift", "p_perm"))
    for name, rs in results.items():
        for key, r in rs.items():
            if key.startswith("forward_vs") or not r.get("n"):
                continue
            print("%-24s %-10s %4d %4d %6.2f %7.3f %-15s %6.3f %6.3f %6.3f" % (
                name, key, r["n"], r["hits"], r["expected"], r["excess_per_person"], r["ci95"],
                r["p_poisson_binomial"], r["p_common_shift"], r["p_system_permutation"]))
    print("wrote", RESULTS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
