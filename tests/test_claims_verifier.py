"""The claims-batch verifier (scripts/rnd/claims/verify_claims.py), on a fixture.

Rules under test: a claim counts only if its claim_zh is an EXACT substring of the
stored title or body of doc_id, and its outlet is that document's site_key; enums are
closed; evidence quotes elsewhere in the file are held to the same rule; a forecast
cannot point at a claim that does not exist; and a failing file is never rewritten.
"""
import copy
import importlib.util
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "rnd" / "claims" / "verify_claims.py"
spec = importlib.util.spec_from_file_location("verify_claims", SCRIPT)
vc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vc)

DOCS = {
    "10": {"site": "epochtimes", "url": "http://e/10", "date": "2026-11-25 09:00:00", "title": "甲某落马内幕",
           "body": "消息人士说，此次事件由乙某推动，丙某配合。\n　　另有人称甲某是丁某的人。"},
    "20": {"site": "gov", "url": "http://g/20", "date": "2026-11-24", "title": "甲某接受审查调查", "body": "甲某涉嫌严重违纪违法"},
}


def claim(n=1, **kw):
    c = {"claim_id": f"t-{n}", "outlet": "epochtimes", "doc_id": 10, "speaker": "消息人士",
         "attribution_chain": ["大纪元", "消息人士"], "sourcing": "anonymous", "source_class": "unnamed_insider",
         "claim_type": "factional", "persons": [{"name_cn": "甲某", "role": "subject"}],
         "claim_zh": "此次事件由乙某推动，丙某配合", "hedge": "reported", "confidence": "high",
         "extracted_by": "hand:test", "extracted_at": "2026-11-29"}
    c.update(kw)
    return c


def data(claims, **extra):
    d = {"meta": {"batch": "t"}, "claims": claims}
    d.update(extra)
    return d


def test_exact_quote_passes_and_stamps():
    d = data([claim()])
    assert vc.verify(d, DOCS) == []
    c = d["claims"][0]
    assert c["quote_verified"] and c["quote_where"] == "body"
    assert c["url"] == "http://e/10" and c["doc_date"] == "2026-11-25"


def test_title_quote_passes():
    d = data([claim(claim_zh="甲某落马内幕")])
    assert vc.verify(d, DOCS) == [] and d["claims"][0]["quote_where"] == "title"


def test_paraphrase_and_whitespace_drift_fail():
    for q in ["此次事件由乙某推动丙某配合", "此次事件由乙某推动， 丙某配合", "乙某推动了此事"]:
        fails = vc.verify(data([claim(claim_zh=q)]), DOCS)
        assert any("substring" in f[1] for f in fails), q


def test_quote_spanning_a_line_break_fails():
    fails = vc.verify(data([claim(claim_zh="丙某配合。另有人称")]), DOCS)
    assert fails


def test_outlet_must_match_site():
    fails = vc.verify(data([claim(outlet="ntdtv")]), DOCS)
    assert any("site_key" in f[1] for f in fails)


def test_closed_enums_and_required_fields():
    bad = [claim(1, source_class="insider"), claim(2, sourcing="rumour"), claim(3, claim_type="alliance"),
           claim(4, hedge="maybe"), claim(5, persons=[{"name_cn": "甲某", "role": "friend"}])]
    fails = vc.verify(data(bad), DOCS)
    assert {f[0] for f in fails} == {"t-1", "t-2", "t-3", "t-4", "t-5"}
    c = claim(6)
    del c["speaker"]
    assert vc.verify(data([c]), DOCS)


def test_confirmed_needs_official_doc():
    c = claim(corroboration={"status": "confirmed", "official_doc_id": None})
    assert vc.verify(data([c]), DOCS)


def test_missing_document_and_duplicate_id():
    fails = vc.verify(data([claim(1, doc_id=99), claim(1)]), DOCS)
    reasons = {f[1] for f in fails}
    assert "document not found" in reasons and "duplicate claim_id" in reasons


def test_evidence_quotes_outside_claims_are_checked():
    good = {"label": "corpus", "doc_id": 20, "quote": "甲某涉嫌严重违纪违法"}
    bad = {"label": "outlet_text", "doc_id": 10, "quote": "甲某是戊某的人"}
    d = data([claim()], ties=[{"evidence": [good, bad, {"label": "officials.db", "note": "not quoted"}]}])
    fails = vc.verify(d, DOCS)
    assert len(fails) == 1 and "quote not found" in fails[0][1]
    assert good["verified"] and good["where"] == "body" and not bad["verified"]


def test_forecast_must_point_at_existing_claim():
    d = data([claim(1)], forecasts=[{"id": "F1", "claims": [1, 2]}])
    fails = vc.verify(d, DOCS)
    assert fails == [("F1", "forecast points at missing claim 2")]


def test_summary_counts():
    d = data([claim(1), claim(2, source_class="none", sourcing="analysis")])
    vc.verify(d, DOCS)
    s = vc.summarise(d)
    assert s["claims"] == 2 and s["quotes_verified"] == 2
    assert s["by_source_class"] == {"unnamed_insider": 1, "none": 1}
    assert s["persons_by_outlet"]["甲某"] == {"epochtimes": 2}


def _db(tmp_path):
    db = tmp_path / "documents.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE documents (id INTEGER PRIMARY KEY, site_key TEXT, url TEXT, date_published TEXT, "
              "title TEXT, body_text_cn TEXT)")
    for k, v in DOCS.items():
        c.execute("INSERT INTO documents VALUES (?,?,?,?,?,?)", (int(k), v["site"], v["url"], v["date"], v["title"], v["body"]))
    c.commit()
    return db


def test_cli_writes_on_success_and_not_on_failure(tmp_path):
    db = _db(tmp_path)
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps(data([claim()]), ensure_ascii=False), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPT), str(ok), "--db", str(db)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(ok.read_text(encoding="utf-8"))["summary"]["quotes_verified"] == 1

    bad = tmp_path / "bad.json"
    raw = json.dumps(data([claim(claim_zh="不在文中")]), ensure_ascii=False)
    bad.write_text(raw, encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPT), str(bad), "--db", str(db)], capture_output=True, text=True)
    assert r.returncode == 1 and "NOT WRITTEN" in r.stdout
    assert bad.read_text(encoding="utf-8") == raw


def test_committed_batch_is_well_formed():
    """The shipped batch passes every check that needs no database."""
    d = json.load(open(ROOT / "data" / "claims" / "chen-jining-2026.json", encoding="utf-8"))
    fake = {}
    for c in d["claims"]:
        fake.setdefault(str(c["doc_id"]), {"site": c["outlet"], "url": c.get("url"), "date": c.get("doc_date"),
                                            "title": "", "body": ""})
        fake[str(c["doc_id"])]["body"] += c["claim_zh"] + "\n"
    for e in vc.walk_quoted(d):
        fake.setdefault(str(e["doc_id"]), {"site": e.get("site"), "url": "", "date": "", "title": "", "body": ""})
        fake[str(e["doc_id"])]["body"] += e["quote"] + "\n"
    assert vc.verify(copy.deepcopy(d), fake) == []
    assert all(c["quote_verified"] for c in d["claims"]), "the committed file must carry verified quotes"
