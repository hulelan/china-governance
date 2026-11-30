"""Matching logic of scripts/rnd/purges/build_restructuring_test.py.

Pins the pre-registered rules (docs/research/purges-and-restructuring.md, 1.5):
the fall month counts on neither side, windows are half-open the right way,
censoring drops a person whose forward window has not closed, the base rate is
the share of placebo months with an own-system event ahead, and PROV events
apply to every province without leaking into central systems.
"""
import importlib.util
import random
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "brt", Path(__file__).resolve().parents[1] / "scripts/rnd/purges/build_restructuring_test.py")
brt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(brt)


def test_month_index_round_trip():
    assert brt.label(brt.m("2015-07-30")) == "2015-07"
    assert brt.m("2016-01") - brt.m("2015-12") == 1


def test_fall_month_counts_on_neither_side():
    t = brt.m("2018-03")
    ev = [t]
    assert brt.forward_hits(t, 12, ev) == []
    assert brt.reverse_hits(t, 12, ev) == []


def test_window_edges():
    t = brt.m("2015-07")
    ev = [brt.m("2016-07"), brt.m("2016-08"), brt.m("2014-07"), brt.m("2014-06")]
    assert brt.forward_hits(t, 12, ev) == [brt.m("2016-07")]          # t+12 included, t+13 not
    assert brt.reverse_hits(t, 12, ev) == [brt.m("2014-07")]          # t-12 included, t-13 not


def test_base_rate_single_event():
    # One event at month 10; placebo months 0..19, W=3: months 7,8,9 have it ahead.
    assert brt.base_rate([10], 3, 0, 19) == 3 / 20
    assert brt.base_rate([10], 3, 0, 19, "reverse") == 3 / 20        # months 11,12,13


def test_poisson_binomial():
    assert abs(brt.poisson_binomial_sf([0.5, 0.5], 1) - 0.75) < 1e-12
    assert brt.poisson_binomial_sf([0.5], 2) == 0.0
    assert brt.poisson_binomial_sf([0.2, 0.3], 0) == 1.0


def test_censoring_and_own_system_only():
    as_of, start = 100, 0
    persons = [
        {"name": "a", "t": 50, "system": "MIL", "cluster": "50"},
        {"name": "b", "t": 50, "system": "UF", "cluster": "50"},
        {"name": "late", "t": 95, "system": "MIL", "cluster": "95"},   # 95+12 > 100: censored
    ]
    ev = {"MIL": [55], "UF": [30]}
    r = brt.run_window(persons, ev, 12, as_of, start, rng=random.Random(1), n_perm=200, n_boot=200)
    assert r["n"] == 2
    assert r["hits"] == 1                                             # MIL hit; UF event is before
    hit = {p["name"]: p["matched"] for p in r["persons"]}
    assert hit["a"] == [brt.label(55)] and hit["b"] == []
    rv = brt.run_window(persons, ev, 24, as_of, start, "reverse", rng=random.Random(1), n_perm=200, n_boot=200)
    assert {p["name"]: bool(p["matched"]) for p in rv["persons"]} == {"a": False, "b": True}


def test_expected_equals_sum_of_system_base_rates():
    as_of, start = 60, 0
    persons = [{"name": str(i), "t": 10 + i, "system": "MIL", "cluster": str(i)} for i in range(5)]
    ev = {"MIL": [30]}
    r = brt.run_window(persons, ev, 6, as_of, start, rng=random.Random(1), n_perm=50, n_boot=50)
    assert abs(r["expected"] - round(5 * brt.base_rate([30], 6, 0, 54), 2)) < 1e-9


def test_prov_events_reach_every_province_but_not_central():
    persons = [{"system": "PROV:gd"}, {"system": "PROV:sc"}, {"system": "MIL"}]
    out = brt.expand_prov({"PROV": [5], "MIL": [7]}, persons)
    assert out["PROV:gd"] == [5] and out["PROV:sc"] == [5]
    assert out["MIL"] == [7]


def test_plan_tagging_needs_keyword_and_verb():
    changes = {"structural_verbs": ["组建", "划入"], "prov_keyword": "地方机构改革",
               "system_keywords": {"MIL": ["退役军人"], "UF": ["统战"]},
               "plans": [{"id": "p", "date": "2018-03", "name": "x", "doc_ids": [1]}]}
    docs = {"1": {"body": "组建退役军人事务部。统战工作很重要。深化地方机构改革。"}}
    ev = brt.tag_plans(changes, docs)
    assert sorted(e["systems"][0] for e in ev) == ["MIL", "PROV"]     # 统战 sentence has no verb
    assert all(e["evidence"][0]["quote"] in docs["1"]["body"] for e in ev)


def test_person_span_sets_base_rate_and_shift_range():
    # Revision 3: a tier sampled only in months 40..59 gets its base rate over that span.
    as_of, start = 100, 0
    ev = {"PROV:x": [50]}
    p = {"name": "a", "t": 45, "system": "PROV:x", "cluster": "45", "span": (40, 59)}
    r = brt.run_window([p], ev, 12, as_of, start, rng=random.Random(1), n_perm=50, n_boot=50)
    assert r["persons"][0]["base_rate"] == round(brt.base_rate([50], 12, 40, 59), 3)   # 10/20
    assert r["expected"] == 0.5
    # common shift stays inside 40..59: months 40..49 have the event ahead, 50..59 do not
    assert r["p_common_shift"] == 0.5


def test_no_span_is_the_preregistered_global_span():
    as_of, start = 100, 0
    ev = {"MIL": [30, 70]}
    base = [{"name": str(i), "t": 20 + 7 * i, "system": "MIL", "cluster": str(i)} for i in range(6)]
    a = brt.run_window(base, ev, 12, as_of, start, rng=random.Random(3), n_perm=100, n_boot=100)
    b = brt.run_window([dict(p, span=(start, None)) for p in base], ev, 12, as_of, start,
                       rng=random.Random(3), n_perm=100, n_boot=100)
    assert a == b
