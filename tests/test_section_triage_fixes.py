"""Crawler fixes from the 2026-11 section triage (docs/working/section-triage-2026-11.md).
No network: fetches are monkeypatched.

  * govcms zone breaker: the dept group died at its 1800 s cap inside the Chongqing
    timeouts every night, so 34 district sites after them were never reached;
  * sz_invest: https to *.sz.gov.cn fails the TLS handshake (curl rc=35) since
    2026-05-08, so nine sections stored nothing for seven months;
  * guancha: the lowercase channels answer with the homepage, and the 340 KB homepage
    floor went blind when the homepage shrank.
"""
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crawlers import govcms, guancha, sz_invest  # noqa: E402


# --------------------------------------------------------------------------- govcms

@pytest.fixture()
def fresh_zones(monkeypatch):
    monkeypatch.setattr(govcms, "_zone_state", {})
    return govcms


@pytest.mark.parametrize("url,zone", [
    ("https://cgj.cq.gov.cn/zwgk/", "cq.gov.cn"),
    ("http://www.mwr.gov.cn/zw/", "mwr.gov.cn"),
    ("https://jyt.fujian.gov.cn/xxgk/", "fujian.gov.cn"),
    ("https://www.12371.cn/special/", "12371.cn"),
])
def test_zone_of(url, zone):
    assert govcms.zone_of(url) == zone


def test_breaker_trips_on_consecutive_timeouts_across_hosts(fresh_zones, monkeypatch):
    calls = []

    def dead(url, **kw):
        calls.append(url)
        raise urllib.error.URLError("timed out")
    monkeypatch.setattr(govcms, "fetch", dead)
    hosts = ["cgj", "czj", "dsjj", "fzggw", "jw", "kjj"]
    for h in hosts[:4]:
        with pytest.raises(urllib.error.URLError):
            govcms._zfetch(f"https://{h}.cq.gov.cn/x/", headers={})
    assert govcms.zone_tripped("https://jw.cq.gov.cn/")
    with pytest.raises(govcms.ZoneTripped):          # refused WITHOUT a network call
        govcms._zfetch("https://jw.cq.gov.cn/x/", headers={})
    assert len(calls) == 4
    assert govcms.tripped_zones() == ["cq.gov.cn"]
    # another zone is unaffected
    assert not govcms.zone_tripped("https://jyt.fujian.gov.cn/")


def test_breaker_needs_two_hosts_and_ignores_http_status(fresh_zones, monkeypatch):
    def dead(url, **kw):
        raise urllib.error.URLError("timed out")
    monkeypatch.setattr(govcms, "fetch", dead)
    for _ in range(6):                               # one flaky host never trips a zone
        with pytest.raises(urllib.error.URLError):
            govcms._zfetch("https://only.cq.gov.cn/x/")
    assert not govcms.zone_tripped("https://only.cq.gov.cn/")

    def gone(url, **kw):                             # a 404 is a LIVE host
        raise urllib.error.HTTPError(url, 404, "nf", {}, None)
    monkeypatch.setattr(govcms, "_zone_state", {})
    monkeypatch.setattr(govcms, "fetch", gone)
    for h in ("a", "b", "c", "d", "e"):
        with pytest.raises(urllib.error.HTTPError):
            govcms._zfetch(f"https://{h}.mwr.gov.cn/x/")
    assert not govcms.zone_tripped("https://www.mwr.gov.cn/")


def test_breaker_success_resets_the_count(fresh_zones, monkeypatch):
    state = {"ok": False}

    def flaky(url, **kw):
        if state["ok"]:
            return "<html>ok</html>"
        raise urllib.error.URLError("timed out")
    monkeypatch.setattr(govcms, "fetch", flaky)
    for h in ("a", "b", "c"):
        with pytest.raises(urllib.error.URLError):
            govcms._zfetch(f"https://{h}.cq.gov.cn/")
    state["ok"] = True
    govcms._zfetch("https://d.cq.gov.cn/")
    state["ok"] = False
    for h in ("e", "f", "g"):
        with pytest.raises(urllib.error.URLError):
            govcms._zfetch(f"https://{h}.cq.gov.cn/")
    assert not govcms.zone_tripped("https://x.cq.gov.cn/")     # 3 since the success, not 6


def test_crawl_site_skips_a_tripped_zone_without_touching_the_db(fresh_zones):
    govcms._zone_state["cq.gov.cn"] = {"fails": 9, "hosts": {"a", "b"}, "tripped": True}

    class NoDB:
        def execute(self, *a, **k):
            raise AssertionError("a skipped site must not write")
    n = govcms.crawl_site(NoDB(), "cq_x", {"base_url": "https://x.cq.gov.cn",
                                            "admin_level": "provincial", "sections": ["/a/"]})
    assert n == 0


def test_group_only_flag_rejects_sites_outside_the_group(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["govcms", "--group", "dept", "--only", "mwr"])
    with pytest.raises(SystemExit) as e:
        govcms.main()
    assert e.value.code == 2 and "not in group" in capsys.readouterr().out


# --------------------------------------------------------------------------- sz_invest

def test_sz_invest_http_fallback_shape():
    assert sz_invest.http_fallback("https://www.sz.gov.cn/cn/a/index.html") == "http://www.sz.gov.cn/cn/a/index.html"
    assert sz_invest.http_fallback("http://www.sz.gov.cn/") == ""


def test_sz_invest_retries_over_http_after_a_tls_failure(monkeypatch):
    monkeypatch.setattr(sz_invest, "_HTTP_ONLY_HOSTS", set())
    seen = []

    def run(cmd, **kw):
        url = cmd[-1]
        seen.append(url)
        ok = url.startswith("http://")
        return subprocess.CompletedProcess(cmd, 0 if ok else 35, stdout="x" * 500 if ok else "", stderr="")
    monkeypatch.setattr(sz_invest.subprocess, "run", run)
    out = sz_invest._fetch("https://www.sz.gov.cn/cn/a/index.html")
    assert out == "x" * 500
    assert seen == ["https://www.sz.gov.cn/cn/a/index.html", "http://www.sz.gov.cn/cn/a/index.html"]
    # the host is remembered: the next fetch goes straight to http (one wasted handshake per host)
    seen.clear()
    sz_invest._fetch("https://www.sz.gov.cn/cn/b/index.html")
    assert seen == ["http://www.sz.gov.cn/cn/b/index.html"]


# --------------------------------------------------------------------------- guancha

def test_guancha_dead_channels_are_not_configured():
    for dead in ("politics", "economy", "internation"):
        assert dead not in guancha.SECTION_PAGES
    assert "ZhengZhi" in guancha.SECTION_PAGES and "CaiJing" in guancha.SECTION_PAGES


def test_guancha_homepage_fallback_detected_below_the_old_floor():
    home = 232_865                                  # the measured homepage, under the 340 KB floor
    assert guancha.is_homepage_fallback("x" * home, home)
    assert guancha.is_homepage_fallback("x" * (home + 900), home)
    assert not guancha.is_homepage_fallback("x" * 62_136, home)      # /ZhengZhi/
    assert guancha.is_homepage_fallback("x" * 350_000)              # the old floor still holds
