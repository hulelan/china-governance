"""Repair finmedia bodies stored before `body_cut` existed.

WHY. The finmedia <p>-density extractor had no notion of WHERE a paragraph sits,
so a related-articles rail, a flash ticker or a site map printed in <p> landed in
the body: yicai bodies ended with other articles' summaries (and opened with the
share pop-up's instruction line), tmtpost's with the 快讯 ticker and the licence
footer, chinanews' with the 经济新闻精选 rail, sina's with its site map.
`body_cut` (crawlers/finmedia.py:cut_html) fixed NEW rows on 2026-11-25. Rows
stored earlier keep the contamination, and no nightly pass will ever repair them:
the crawlers skip a URL that is already held.

SELECTION IS FUNCTIONAL, NOT BY DATE. A row is a candidate only when its stored
body demonstrably carries text from outside the article:
  * with HTML (the saved raw page, or a re-fetch): `foreign_lines()` lists the
    stored lines that do NOT occur inside the article container `cut_html`
    returns, plus the lines the site's `para_drop` names. Non-empty = detected.
  * without HTML: `signature_hits()` matches site-specific chrome strings
    measured on the held rows (the licence footer, the share line, the rail's
    header ...). A hit is what justifies spending a fetch.
The date is never consulted: a row crawled after 2026-11-25 through a path that
bypassed body_cut is caught, and a row crawled before it from a page with no rail
is left alone.

A WRITE IS A STRICT IMPROVEMENT OR NOTHING (`judge()`):
  1. the new body clears the site's body floor (it is never emptied);
  2. it is shorter than the stored one;
  3. its lines are one CONTIGUOUS run of the stored lines, so it starts with the
     same article text and nothing in it is new (a re-fetched page that was
     edited since fails here, as `page_changed`);
  4. every removed line is foreign (outside the container, or a para_drop line):
     no article text is lost. This is the check that caught chinanews' last
     paragraph, which the body_cut end marker left as an unclosed <p>;
  5. the contamination is gone: no foreign line and no signature remain.

HTML SOURCE. The saved raw page is preferred, and the file is checked to exist
and be non-trivial (raw_html_path is a dangling pointer on some sites, see
CLAUDE.md). Otherwise the article is re-fetched at the site's delay (at least
1 s), and a host that fails HOST_FAIL_LIMIT times in a row is not tried again
this run. Fetching happens only with --apply or --fetch.

AUDIT (reversible). finmedia_body_repairs(doc_id, site_key, source, old_len,
new_len, removed_head, removed_tail, old_body, new_body, repaired_at,
reverted_at). `--revert` restores every audited row whose body is still exactly
the one written here. Every UPDATE is guarded `WHERE id=? AND body_text_cn=?`,
so a row another writer changed since the scan is skipped, never clobbered.

WRITES base.write_with_retry / commit_with_retry, commit every 100 rows, exit 1
if any write was skipped on a lock. Refuses while the nightly lock exists or
inside the nightly window (05:30-15:00 UTC) unless --force.

After --apply: doc_search_seg re-segments the changed rows in Phase 2c by its
body_len fingerprint (doc_search_seg_state); doc_search / documents_fts are
trigger-synced.

  python3 scripts/rnd/backfill/repair_finmedia_bodies.py --dry-run
  python3 scripts/rnd/backfill/repair_finmedia_bodies.py --dry-run --site yicai --fetch
  python3 scripts/rnd/backfill/repair_finmedia_bodies.py --apply
  python3 scripts/rnd/backfill/repair_finmedia_bodies.py --revert
"""
import argparse
import html as H
import json
import os
import random
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from crawlers import finmedia as F  # noqa: E402

LOCK_DIR = Path("/tmp/china-governance-daily-sync.lock.d")
HOST_FAIL_LIMIT = 5
MIN_DELAY = 1.0
MIN_RAW_BYTES = 2000          # below this a "saved page" is a stub, not the article
REPAIR_MIN_CJK = 20           # never write a body thinner than one real sentence
WRITE_STATUSES = ("improve", "improve_short", "restore")
WS = re.compile(r"\s+")

# Text-only chrome signatures, per site, measured on the held rows (see
# docs/working/finmedia-body-repair.md). Used to decide whether a row WITHOUT
# saved HTML is worth a fetch, and as part of the "contamination is gone" test.
# Each is a string the article container never prints.
SIGNATURES = {
    "tmtpost": [
        r"违法和不良信息：010-53519786",
        r"广播电视节目制作经营许可证：\(京 \) 字第 33215号",
        r"举报邮箱：jubao@tmtpost\.com",
        r"根据《网络安全法》实名制要求，请绑定手机号后发表评论",
    ],
    "yicai": [
        r"打开微信，点击底部的“发现”",
        r"使用“扫一扫”即可将网页分享至朋友圈",
    ],
    "chinanews": [
        r"更多精彩内容请进入.{1,6}频道",
        r"文明上网理性发言，请遵守新闻评论服务协议",
        r"^\s*经济新闻精选：",
    ],
    "sina": [
        r"24小时滚动播报最新的财经资讯和视频",
        r"新浪简介\|广告服务\|About Sina",
        r"产品答疑\|网站律师\|SINA English",
    ],
}
_SIG = {k: [re.compile(p, re.M) for p in v] for k, v in SIGNATURES.items()}


# ------------------------------------------------------------------ detection

def _norm_line(s: str) -> str:
    return WS.sub(" ", s).strip()


def _squash(s: str) -> str:
    return WS.sub("", s)


def body_lines(body: str) -> list:
    return [x for x in (_norm_line(ln) for ln in (body or "").split("\n")) if x]


def container_text(html: str, cfg: dict) -> str:
    """The article container's text with tags DELETED and all whitespace removed.

    Deleting tags (not breaking on them) keeps a paragraph with inline <a>/<strong>
    contiguous, so a stored paragraph is a substring of this exactly when it was
    printed inside the container."""
    cut = F.cut_html(html, cfg)
    clean = F._COMMENT.sub(" ", F._STRIP.sub(" ", cut))
    return _squash(H.unescape(F._TAGS.sub("", clean)))


def _dropped_by_site(line: str, cfg: dict) -> bool:
    return bool(cfg.get("para_drop")) and bool(re.search(cfg["para_drop"], line))


def foreign_lines(body: str, html: str, cfg: dict, ctext: str = None) -> list:
    """Stored lines that came from OUTSIDE the article: not printed inside the
    container, or a chrome line the site's para_drop names. [] = clean."""
    ctext = container_text(html, cfg) if ctext is None else ctext
    out = []
    for ln in body_lines(body):
        if _dropped_by_site(ln, cfg) or _squash(ln) not in ctext:
            out.append(ln)
    return out


def signature_hits(site: str, body: str) -> list:
    return [p.pattern for p in _SIG.get(site, []) if p.search(body or "")]


def site_floor(cfg: dict) -> int:
    return cfg.get("min_body_cjk", F.MIN_BODY_CJK)


def new_body(html: str, cfg: dict) -> str:
    """The current extractor's text for this page, down to REPAIR_MIN_CJK.

    The crawler stores "" below the site floor (80 CJK) because there a thin
    result usually means the extraction FAILED. Here failure is ruled out by
    `judge` (the text is a contiguous run of the stored body and everything
    removed is proven foreign), so a one-sentence yicai flash is kept: it is
    the article. Such writes are labelled `improve_short`."""
    body = F.site_body(html, cfg)
    return body if F._cjk(body) >= REPAIR_MIN_CJK else ""


def locate(old: list, new: list):
    """Where the new lines sit inside the old ones -> (head, tail) removed pieces.

    The new body must be ONE contiguous run of the old lines, except that its
    first line may be the END of an old line and its last line the START of one:
    the container boundary can fall inside what the uncut extractor flattened
    into a single line (chinanews' last paragraph ran on into `【编辑:何颖】`).
    The cut-off remainders are returned as removed pieces and checked exactly
    like whole removed lines. None = not a contiguous run (nothing is written)."""
    k = len(new)
    if not new or k > len(old):
        return None
    for i in range(len(old) - k + 1):
        j = i + k - 1
        if k == 1:
            o = old[i]
            p = o.find(new[0])
            if p < 0:
                continue
            head = old[:i] + ([o[:p]] if o[:p].strip() else [])
            rest = o[p + len(new[0]):]
            return head, ([rest] if rest.strip() else []) + old[i + 1:]
        if not old[i].endswith(new[0]) or not old[j].startswith(new[-1]):
            continue
        if old[i + 1:j] != new[1:-1]:
            continue
        pre, post = old[i][:-len(new[0])], old[j][len(new[-1]):]
        head = old[:i] + ([pre] if pre.strip() else [])
        tail = ([post] if post.strip() else []) + old[j + 1:]
        return head, tail
    return None


def _is_foreign(piece: str, ctext: str, cfg: dict) -> bool:
    return _dropped_by_site(piece, cfg) or _squash(piece) not in ctext


def judge(site: str, old: str, html: str, cfg: dict) -> dict:
    """Decide one row -> {'status', 'new', 'foreign', 'head', 'tail'}.

    status: `clean` (no foreign line, nothing to do); `improve` (write: the
    contamination is removed); `restore` (write: a body_cut row that lost its
    closing paragraph to an unclosed <p>, which the current cut_html gives
    back: the stored lines are the new body's opening run and every added line
    is printed inside the container); or a refusal reason."""
    ctext = container_text(html, cfg)
    foreign = foreign_lines(old, html, cfg, ctext)
    res = {"status": "clean", "new": None, "foreign": foreign, "head": [], "tail": []}
    new = new_body(html, cfg)
    o, n = body_lines(old), body_lines(new)
    if not foreign:
        if new and F._cjk(new) >= site_floor(cfg) and len(new) > len(old) \
                and len(n) > len(o) and n[:len(o)] == o:
            extra = n[len(o):]
            if not any(_is_foreign(x, ctext, cfg) for x in extra) \
                    and not signature_hits(site, new):
                res.update(status="restore", new=new, tail=extra)
        return res
    if not new:
        res["status"] = "new_below_floor"
        return res
    if len(new) >= len(old):
        res["status"] = "not_shorter"
        return res
    where = locate(o, n)
    if where is None:
        res["status"] = "not_contiguous"
        return res
    res["head"], res["tail"] = where
    # A removed piece printed inside the container is article text, unless the
    # new body still carries it: yicai's rail often repeats a sentence of the
    # article it sits under, and dropping the rail's copy loses nothing.
    kept = _squash(new)
    if any(not _is_foreign(x, ctext, cfg) and _squash(x) not in kept
           for x in res["head"] + res["tail"]):
        res["status"] = "would_lose_article_text"
        return res
    if foreign_lines(new, html, cfg, ctext) or signature_hits(site, new):
        res["status"] = "contamination_remains"
        return res
    res["new"] = new
    res["status"] = "improve" if F._cjk(new) >= site_floor(cfg) else "improve_short"
    return res


# ------------------------------------------------------------------ fetching

class HostBreaker:
    """Stop fetching from a host after `limit` CONSECUTIVE failures (any success
    resets), the same rule as scripts/extract_pdf_text.py."""

    def __init__(self, limit=HOST_FAIL_LIMIT):
        self.limit, self.consecutive, self.tripped = limit, {}, set()

    @staticmethod
    def host_of(url):
        from urllib.parse import urlparse
        return (urlparse(url or "").netloc or "").lower()

    def is_open(self, url):
        return self.host_of(url) in self.tripped

    def record(self, url, ok):
        h = self.host_of(url)
        if ok:
            self.consecutive[h] = 0
            return
        self.consecutive[h] = self.consecutive.get(h, 0) + 1
        if self.consecutive[h] >= self.limit:
            self.tripped.add(h)


def read_raw(root: Path, raw_path: str):
    """The saved page, or None when the pointer is empty, dangling or a stub."""
    if not raw_path:
        return None
    p = root / raw_path
    try:
        if not p.is_file() or p.stat().st_size < MIN_RAW_BYTES:
            return None
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


# ------------------------------------------------------------------ DB

def _connect_ro(db: Path):
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def _connect_rw(db: Path):
    conn = sqlite3.connect(str(db), timeout=30)
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def ensure_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS finmedia_body_repairs (
        doc_id INTEGER NOT NULL, site_key TEXT NOT NULL, source TEXT NOT NULL, method TEXT NOT NULL,
        old_len INTEGER NOT NULL, new_len INTEGER NOT NULL,
        removed_head TEXT, removed_tail TEXT, old_body TEXT NOT NULL,
        new_body TEXT NOT NULL, repaired_at TEXT NOT NULL, reverted_at TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_finmedia_body_repairs_doc "
                 "ON finmedia_body_repairs(doc_id)")
    conn.commit()


def default_sites():
    return [k for k, c in F.SITES.items() if c.get("body_cut") or c.get("body_js")]


def iter_rows(conn, sites, limit=0):
    q = ",".join("?" * len(sites))
    ids = [r[0] for r in conn.execute(
        f"SELECT id FROM documents WHERE site_key IN ({q}) "
        f"AND octet_length(body_text_cn) > 0 ORDER BY id", sites)]
    if limit:
        ids = ids[:limit]
    for k in range(0, len(ids), 500):
        chunk = ids[k:k + 500]
        yield from conn.execute(
            f"SELECT id, site_key, url, body_text_cn, COALESCE(raw_html_path,'') "
            f"FROM documents WHERE id IN ({','.join('?' * len(chunk))}) ORDER BY id",
            chunk).fetchall()


# ------------------------------------------------------------------ run

def run(db: Path, root: Path, *, apply=False, sites=None, limit=0, fetch=False,
        sample_path=None, seed=11, refetch_sites=()):
    from crawlers.base import WriteRetryStats, commit_with_retry, write_with_retry
    sites = sites or default_sites()
    refetch_sites = set(refetch_sites or ())
    conn = _connect_rw(db) if apply else _connect_ro(db)
    if apply:
        ensure_schema(conn)
    fetch = fetch or apply
    stats = WriteRetryStats()
    breaker = HostBreaker()
    last_fetch = defaultdict(float)
    tally = defaultdict(Counter)
    foreign_top = defaultdict(Counter)
    sig_inside = Counter()
    records = []
    written = lost = 0
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t0 = time.time()

    for n, (doc_id, site, url, old, raw_path) in enumerate(iter_rows(conn, sites, limit), 1):
        cfg = F.SITES[site]
        t = tally[site]
        t["rows"] += 1
        html, source = read_raw(root, raw_path), "raw_html"
        if html is None:
            t["no_html"] += 1
            if signature_hits(site, old):
                t["detected_by_signature"] += 1
            elif site in refetch_sites:
                t["fetch_unsignaled"] += 1       # operator's choice: see --refetch-site
            else:
                t["no_html_no_signal"] += 1
                continue
            if not fetch:
                t["needs_fetch"] += 1
                continue
            if not url or breaker.is_open(url):
                t["failed_breaker"] += 1
                continue
            # Never hold the write lock across network time: an open transaction
            # here blocked a concurrent merge_db.py for minutes on 2026-11-30
            # (CLAUDE.md: hold time, not writer count, is the limit).
            if apply and conn.in_transaction:
                commit_with_retry(conn, what="repair_finmedia before fetch")
            delay = max(MIN_DELAY, float(cfg.get("delay", F.REQUEST_DELAY)))
            wait = last_fetch[site] + delay - time.time()
            if wait > 0:
                time.sleep(wait)
            try:
                html = F.fetch(url, headers=F.BROWSER_UA)
                ok = bool(html) and len(html) >= MIN_RAW_BYTES
            except Exception as e:                       # noqa: BLE001
                print(f"  fetch failed id={doc_id} {url}: {e}", flush=True)
                ok = False
            last_fetch[site] = time.time()
            breaker.record(url, ok)
            if not ok:
                t["failed_fetch"] += 1
                continue
            source = "refetch"
        res = judge(site, old, html, cfg)
        if res["status"] == "clean":
            if signature_hits(site, old):
                sig_inside[site] += 1          # a signature the container itself prints
            t["clean"] += 1
            continue
        st = res["status"]
        if st != "restore":
            t["detected"] += 1
        for ln in res["foreign"][:40]:
            foreign_top[site][ln[:40]] += 1
        t[st] += 1
        if st not in WRITE_STATUSES:
            records.append((doc_id, site, st, old, None, res))
            continue
        new = res["new"]
        records.append((doc_id, site, st, old, new, res))
        if not apply:
            continue
        before = conn.total_changes
        ok = write_with_retry(
            conn, "UPDATE documents SET body_text_cn=? WHERE id=? AND body_text_cn=?",
            (new, doc_id, old), stats=stats, what=f"repair_finmedia id={doc_id}")
        if ok and conn.total_changes != before:
            write_with_retry(
                conn, "INSERT INTO finmedia_body_repairs (doc_id, site_key, source, method, old_len, "
                      "new_len, removed_head, removed_tail, old_body, new_body, repaired_at) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (doc_id, site, source, st, len(old), len(new), "\n".join(res["head"]),
                 "\n".join(res["tail"]), old, new, now),
                stats=stats, what=f"repair_finmedia audit id={doc_id}")
            written += 1
            t["restored" if st == "restore" else "repaired"] += 1
            t[f"written_{source}"] += 1
            if written % 50 == 0:
                commit_with_retry(conn, what=f"repair_finmedia @{written}")
            if written % 200 == 0:
                print(f"  …{written} written ({time.time() - t0:.0f}s)", flush=True)
        elif ok:
            lost += 1
            t["changed_since_scan"] += 1
        else:
            t["skipped_lock"] += 1
        if n % 2000 == 0:
            print(f"  scanned {n} ({time.time() - t0:.0f}s)", flush=True)
    if apply:
        commit_with_retry(conn, what="repair_finmedia final")
        conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
    conn.close()

    cols = ["rows", "no_html", "detected", "detected_by_signature", "improve", "improve_short", "repaired",
            "restore", "restored", "fetch_unsignaled", "written_refetch",
            "not_contiguous", "would_lose_article_text", "not_shorter", "new_below_floor",
            "contamination_remains", "needs_fetch", "failed_fetch", "failed_breaker",
            "no_html_no_signal", "changed_since_scan", "skipped_lock"]
    print(f"\n{'site':10s} " + " ".join(f"{c[:11]:>11s}" for c in cols))
    for s in sorted(tally, key=lambda s: -tally[s]["detected"]):
        print(f"{s:10s} " + " ".join(f"{tally[s][c]:11d}" for c in cols))
    print("\nMost frequent foreign lines (first 40 chars) per site:")
    for s in sorted(foreign_top):
        print(f"  [{s}]")
        for ln, c in foreign_top[s].most_common(6):
            print(f"    {c:5d}  {ln}")
    if sig_inside:
        print(f"\nSignature present but the container prints it (row left alone): {dict(sig_inside)}")
    if breaker.tripped:
        print(f"\nHosts tripped by the breaker: {sorted(breaker.tripped)}")
    if sample_path:
        dump_sample(records, sample_path, seed)
    print(f"\n{'APPLIED' if apply else 'DRY RUN'}: {written} repaired, {lost} changed since "
          f"the scan, {stats.retried} lock retries, {stats.skipped} writes skipped on lock "
          f"({time.time() - t0:.0f}s).")
    return {"tally": {k: dict(v) for k, v in tally.items()}, "written": written,
            "skipped": stats.skipped}


def dump_sample(records, path, seed):
    """Up to 15 random rows per (site, status) as JSON lines, for the hand-check."""
    rng = random.Random(seed)
    by = defaultdict(list)
    for r in records:
        by[(r[1], r[2])].append(r)
    with open(path, "w", encoding="utf-8") as fh:
        for key in sorted(by):
            for doc_id, site, st, old, new, res in rng.sample(by[key], min(15, len(by[key]))):
                fh.write(json.dumps({
                    "id": doc_id, "site": site, "status": st, "old_len": len(old),
                    "new_len": len(new) if new else None,
                    "old_head": old[:120], "old_tail": old[-300:],
                    "new_head": (new or "")[:120], "new_end": (new or "")[-200:],
                    "removed_head": res["head"][:5], "removed_tail": res["tail"][:8],
                    "foreign": res["foreign"][:8]}, ensure_ascii=False) + "\n")


def revert(db: Path):
    from crawlers.base import WriteRetryStats, commit_with_retry, write_with_retry
    conn = _connect_rw(db)
    ensure_schema(conn)
    stats = WriteRetryStats()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute("SELECT rowid, doc_id, old_body, new_body FROM finmedia_body_repairs "
                        "WHERE reverted_at IS NULL ORDER BY rowid DESC").fetchall()
    done = 0
    for rid, doc_id, old, new in rows:
        before = conn.total_changes
        if not write_with_retry(conn, "UPDATE documents SET body_text_cn=? WHERE id=? "
                                      "AND body_text_cn=?", (old, doc_id, new),
                                stats=stats, what=f"revert id={doc_id}"):
            continue
        if conn.total_changes == before:
            continue                                  # changed since; do not clobber
        write_with_retry(conn, "UPDATE finmedia_body_repairs SET reverted_at=? WHERE rowid=?",
                         (now, rid), stats=stats)
        done += 1
        if done % 100 == 0:
            commit_with_retry(conn, what="repair_finmedia revert")
    commit_with_retry(conn, what="repair_finmedia revert final")
    conn.close()
    print(f"Reverted {done} of {len(rows)} audited repairs ({stats.skipped} skipped on lock).")
    return stats.skipped


def other_writers() -> list:
    """Known long writers of documents.db, by INTERPRETER command line (a
    pgrep on the script name alone matches its own ssh/bash wrapper)."""
    import subprocess
    try:
        out = subprocess.run(["pgrep", "-af", r"python3? (-u )?scripts/merge_db\.py"],
                             capture_output=True, text=True).stdout
    except OSError:
        return []
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def in_nightly_window(now=None) -> bool:
    now = now or datetime.now(timezone.utc)
    m = now.hour * 60 + now.minute
    return 5 * 60 + 30 <= m < 15 * 60


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true", help="read-only report")
    g.add_argument("--apply", action="store_true", help="write repairs + audit")
    g.add_argument("--revert", action="store_true", help="undo every audited repair")
    p.add_argument("--db", default=os.environ.get("SQLITE_PATH", str(ROOT / "documents.db")))
    p.add_argument("--root", default=str(ROOT), help="repo root holding raw_html/")
    p.add_argument("--site", action="append", help="limit to site_key (repeatable)")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--fetch", action="store_true",
                   help="in --dry-run, also re-fetch rows without saved HTML (writes nothing)")
    p.add_argument("--refetch-site", action="append",
                   help="re-fetch EVERY row of this site that has no saved HTML, signature "
                        "or not (repeatable). For a defect text cannot reveal: chinanews' "
                        "lost closing paragraph leaves no chrome behind")
    p.add_argument("--sample", help="write a JSONL hand-check sample here")
    p.add_argument("--force", action="store_true", help="ignore the nightly lock and window")
    a = p.parse_args(argv)
    if a.site:
        bad = [s for s in a.site if s not in F.SITES]
        if bad:
            p.error(f"unknown site(s): {bad}")
    if (a.apply or a.revert) and not a.force:
        if LOCK_DIR.exists():
            print(f"REFUSING: {LOCK_DIR} exists (daily_sync is running).")
            return 2
        if in_nightly_window():
            print("REFUSING: inside the nightly window (05:30-15:00 UTC).")
            return 2
        other = other_writers()
        if other:
            print(f"REFUSING: another writer is running: {other}")
            return 2
    db = Path(a.db)
    if a.revert:
        return 1 if revert(db) else 0
    res = run(db, Path(a.root), apply=a.apply, sites=a.site, limit=a.limit, fetch=a.fetch,
              sample_path=a.sample, refetch_sites=a.refetch_site or ())
    if res["skipped"]:
        print(f"FAILED: {res['skipped']} writes were not stored (DB locked). Re-run to finish.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
