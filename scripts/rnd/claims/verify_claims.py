#!/usr/bin/env python3
"""Verify a claims batch (data/claims/<batch>.json) against the stored documents.

Modelled on scripts/rnd/purges/build_purges.py. For every claim it requires

  * `claim_zh` to be an EXACT substring of the stored `title` or `body_text_cn` of
    `doc_id` (no normalisation: a quote that needs whitespace folding to match is a
    quote nobody can find by Ctrl-F),
  * `outlet` to equal that document's `site_key` (a claim is attributed to the site
    that published it, so a mismatch is a mis-attribution, not a typo),
  * the enums in data/claims/README.md (sourcing, source_class, claim_type, hedge,
    confidence, person role, corroboration status) and the required fields,

and stamps the derived fields `url`, `doc_date`, `quote_where`, `quote_verified`.
Every other dict in the file labelled "corpus" or "outlet_text" (names_resolved and
ties evidence) is checked the same way: its `quote` must be in its `doc_id`.
Forecasts must point at claim numbers that exist. A derived `summary` counts claims
by outlet, claim_type and source_class.

Exit status 1, and NOTHING written, if any check fails.

    python3 scripts/rnd/claims/verify_claims.py data/claims/chen-jining-2026.json --ssh root@104.236.88.45
    python3 scripts/rnd/claims/verify_claims.py data/claims/chen-jining-2026.json --db documents.db --check
"""
import argparse
import collections
import json
import sqlite3
import subprocess
import sys

SOURCING = {"named", "anonymous", "official_relay", "other_outlet", "analysis", "social_media"}
SOURCE_CLASS = {"named", "unnamed_insider", "none"}
CLAIM_TYPE = {"investigated", "detained", "removed", "next_to_fall", "patron_protege", "factional",
              "appointment", "health", "policy_internal", "military", "other"}
HEDGE = {"asserted", "reported", "rumored", "speculative"}
CONFIDENCE = {"high", "medium", "low"}
ROLE = {"subject", "patron", "protege", "associate", "accuser"}
CORR = {"unchecked", "confirmed", "contradicted", "unresolved"}
REQUIRED = ["claim_id", "outlet", "doc_id", "speaker", "attribution_chain", "sourcing", "source_class",
            "claim_type", "persons", "claim_zh", "hedge", "confidence", "extracted_by", "extracted_at"]
QUOTED_LABELS = {"corpus", "outlet_text"}

_FETCH = r'''
import json, sqlite3, sys
ids = %s
c = sqlite3.connect("file:documents.db?mode=ro", uri=True)
c.execute("PRAGMA busy_timeout=30000")
out = {}
for k in range(0, len(ids), 400):
    chunk = ids[k:k + 400]
    for r in c.execute("SELECT id, site_key, url, date_published, title, body_text_cn FROM documents "
                       "WHERE id IN (%%s)" %% ",".join("?" * len(chunk)), chunk):
        out[str(r[0])] = {"site": r[1], "url": r[2], "date": r[3], "title": r[4], "body": r[5]}
sys.stdout.write(json.dumps(out, ensure_ascii=False))
'''


def walk_quoted(node):
    """Yield every evidence dict carrying a quoted label, anywhere outside `claims`."""
    if isinstance(node, dict):
        if node.get("label") in QUOTED_LABELS:
            yield node
        for k, v in node.items():
            if k != "claims":
                yield from walk_quoted(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk_quoted(v)


def doc_ids(data):
    ids = {c["doc_id"] for c in data.get("claims", []) if c.get("doc_id")}
    ids |= {e["doc_id"] for e in walk_quoted(data) if e.get("doc_id")}
    return ids


def fetch_local(db, ids):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out = {}
    for i in ids:
        r = c.execute("SELECT id, site_key, url, date_published, title, body_text_cn "
                      "FROM documents WHERE id=?", (i,)).fetchone()
        if r:
            out[str(r[0])] = {"site": r[1], "url": r[2], "date": r[3], "title": r[4], "body": r[5]}
    return out


def fetch_ssh(host, remote_dir, ids):
    script = _FETCH % json.dumps(sorted(ids))
    p = subprocess.run(["ssh", host, f"cd {remote_dir} && .venv/bin/python3 -"],
                       input=script.encode(), capture_output=True)
    if p.returncode != 0:
        sys.exit("remote fetch failed:\n" + p.stderr.decode()[-2000:])
    return json.loads(p.stdout.decode())


def where_in(doc, quote):
    if quote and quote in (doc.get("body") or ""):
        return "body"
    if quote and quote in (doc.get("title") or ""):
        return "title"
    return None


def check_claim(c, docs):
    """Return a list of problems for one claim; stamps derived fields when the quote holds."""
    probs = [f"missing {f}" for f in REQUIRED if c.get(f) in (None, "", [])
             and not (f == "persons" and c.get(f) == [])]
    for field, allowed in (("sourcing", SOURCING), ("source_class", SOURCE_CLASS), ("claim_type", CLAIM_TYPE),
                           ("hedge", HEDGE), ("confidence", CONFIDENCE)):
        if c.get(field) not in allowed:
            probs.append(f"{field}={c.get(field)!r} not in {sorted(allowed)}")
    for p in c.get("persons") or []:
        if not p.get("name_cn") or p.get("role") not in ROLE:
            probs.append(f"bad person {p}")
    corr = c.get("corroboration")
    if corr is not None:
        if corr.get("status") not in CORR:
            probs.append(f"corroboration.status={corr.get('status')!r}")
        if corr.get("status") == "confirmed" and not corr.get("official_doc_id"):
            probs.append("confirmed corroboration needs an official_doc_id")
    c["quote_verified"] = False
    doc = docs.get(str(c.get("doc_id")))
    if doc is None:
        probs.append("document not found")
        return probs
    if c.get("outlet") != doc.get("site"):
        probs.append(f"outlet {c.get('outlet')!r} != stored site_key {doc.get('site')!r}")
    w = where_in(doc, c.get("claim_zh"))
    if w is None:
        probs.append("claim_zh is not a substring of title or body_text_cn")
        return probs
    c.update(quote_verified=True, quote_where=w, url=doc.get("url"), doc_date=(doc.get("date") or "")[:10])
    return probs


def verify(data, docs):
    """Check everything; mutate `data` with derived fields. Returns [(where, problem)]."""
    failures = []
    seen = set()
    for c in data.get("claims", []):
        cid = c.get("claim_id")
        if cid in seen:
            failures.append((cid, "duplicate claim_id"))
        seen.add(cid)
        failures += [(cid, p) for p in check_claim(c, docs)]
    for ev in walk_quoted(data):
        ev["verified"] = False
        doc = docs.get(str(ev.get("doc_id")))
        if doc is None:
            failures.append((f"evidence doc {ev.get('doc_id')}", "document not found"))
            continue
        w = where_in(doc, ev.get("quote"))
        if w is None:
            failures.append((f"evidence doc {ev.get('doc_id')}", f"quote not found: {ev.get('quote')!r}"))
            continue
        ev.update(verified=True, where=w, site=doc.get("site"), url=doc.get("url"),
                  doc_date=(doc.get("date") or "")[:10])
    nums = {int(c["claim_id"].rsplit("-", 1)[1]) for c in data.get("claims", []) if c.get("claim_id")}
    for f in data.get("forecasts", []):
        for n in f.get("claims", []):
            if n not in nums:
                failures.append((f.get("id"), f"forecast points at missing claim {n}"))
    return failures


def summarise(data):
    cl = data.get("claims", [])
    by = lambda key: dict(collections.Counter(c.get(key) for c in cl).most_common())
    person_by_outlet = collections.defaultdict(collections.Counter)
    for c in cl:
        for p in c.get("persons") or []:
            person_by_outlet[p["name_cn"]][c["outlet"]] += 1
    return {
        "claims": len(cl),
        "quotes_verified": sum(1 for c in cl if c.get("quote_verified")),
        "documents": len({c["doc_id"] for c in cl}),
        "by_outlet": by("outlet"),
        "by_claim_type": by("claim_type"),
        "by_source_class": by("source_class"),
        "by_sourcing": by("sourcing"),
        "by_outlet_and_source_class": {o: dict(collections.Counter(c["source_class"] for c in cl if c["outlet"] == o))
                                       for o in by("outlet")},
        "persons_by_outlet": {k: dict(v) for k, v in sorted(person_by_outlet.items(), key=lambda kv: -sum(kv[1].values()))},
        "evidence_quotes_verified": sum(1 for e in walk_quoted(data) if e.get("verified")),
        "forecasts": len(data.get("forecasts", [])),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data")
    ap.add_argument("--db", help="local documents.db (read-only)")
    ap.add_argument("--ssh", help="user@host holding documents.db")
    ap.add_argument("--remote-dir", default="/root/china-governance")
    ap.add_argument("--check", action="store_true", help="verify only; do not rewrite the file")
    a = ap.parse_args()
    if bool(a.db) == bool(a.ssh):
        ap.error("give exactly one of --db or --ssh")
    data = json.load(open(a.data, encoding="utf-8"))
    ids = doc_ids(data)
    docs = fetch_local(a.db, ids) if a.db else fetch_ssh(a.ssh, a.remote_dir, ids)
    failures = verify(data, docs)
    data["summary"] = summarise(data)
    s = data["summary"]
    print("claims %d, quotes verified %d, documents %d; evidence quotes verified %d; forecasts %d"
          % (s["claims"], s["quotes_verified"], s["documents"], s["evidence_quotes_verified"], s["forecasts"]))
    print("by outlet:", s["by_outlet"])
    print("by source_class:", s["by_source_class"])
    for where, why in failures:
        print("  FAIL", where, why)
    if failures:
        print("NOT WRITTEN: %d failure(s)" % len(failures))
        return 1
    if not a.check:
        json.dump(data, open(a.data, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("wrote", a.data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
