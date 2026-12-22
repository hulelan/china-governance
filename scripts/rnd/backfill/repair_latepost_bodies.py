"""Strip NetEase page chrome off LatePost bodies stored before the crawler cut.

WHY. `crawlers/latepost.py` read the article out of 163.com's `post_body`
container, but that container also holds NetEase's own page furniture: a
`post_statement` div (the 特别声明 and its English Notice), the 阅读下一篇 /
相关推荐 rail and the comment widget's inline <script>. The end-marker list
never matched any of it, so the extractor stored article text followed by site
text. On 2026-12-22 all 476 held LatePost bodies carried the statement at the
tail (673,386 characters of chrome). The crawler now stops at
`<div class="post_statement` with the statement text as a backstop; rows
already stored are never re-fetched, so they need this one-off pass.

SELECTION is by CONTENT, not by date. A body is a candidate only when it
contains the full statement marker, and a write happens only when:

  1. the statement and the Notice are both present after the cut point;
  2. what remains is a PREFIX of the old body and is at least MIN_BODY chars;
  3. no chrome signature is left in the remainder (阅读下一篇, Tie.init, ...);
  4. the removed part is a suffix (the article text is never edited, only the
     page text after it is dropped).

The full marker, not the bare word 特别声明, is what is searched: an article
may use the term and must not be cut.

AUDIT (reversible). latepost_body_repairs(doc_id, old_len, new_len,
removed_len, old_body, new_body, repaired_at, reverted_at). `--revert` restores
every audited row whose body is still exactly the one this script wrote. Every
UPDATE is guarded `WHERE id=? AND body_text_cn=?`, so a row another writer
changed since the scan is skipped, never clobbered.

WRITES use base.write_with_retry / commit_with_retry, commit every 50 rows, and
exit 1 if any write was skipped on a lock. Refuses while the nightly lock
exists or inside the nightly window (05:30-15:00 UTC) unless --force.

After --apply: doc_search (trigram) is trigger-synced with the UPDATE;
doc_search_seg is re-segmented by the nightly's body-length fingerprint.

  python3 scripts/rnd/backfill/repair_latepost_bodies.py --dry-run
  python3 scripts/rnd/backfill/repair_latepost_bodies.py --apply
  python3 scripts/rnd/backfill/repair_latepost_bodies.py --revert
"""
import argparse
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from crawlers.base import WriteRetryStats, commit_with_retry, write_with_retry  # noqa: E402
from crawlers.latepost import NOTICE_MARKER, STATEMENT_MARKER  # noqa: E402

SITE_KEY = "latepost"
TABLE = "latepost_body_repairs"
LOCK_DIR = Path("/tmp/china-governance-daily-sync.lock.d")
MIN_BODY = 200
BATCH = 50

# Page text that must not survive the cut. Measured on the 476 held rows; the
# statement itself is checked separately (it is the cut point).
RESIDUAL = (
    STATEMENT_MARKER, NOTICE_MARKER, "阅读下一篇", "返回网易首页",
    "下载网易新闻客户端", "Tie.init", "isShowComments", "热点推荐", "相关推荐",
)


def cut_body(body):
    """Return the cleaned body for one stored text, or None if not cleanable.

    Pure function of the stored text: no HTML, no network, no DB.
    """
    if not body:
        return None
    i = body.find(STATEMENT_MARKER)
    if i < 0:
        return None
    new = body[:i].rstrip()
    if len(new) < MIN_BODY:
        return None
    if body[:len(new)] != new:
        return None
    removed = body[len(new):]
    if STATEMENT_MARKER not in removed or NOTICE_MARKER not in removed:
        return None
    if any(marker in new for marker in RESIDUAL):
        return None
    return new


def classify(body):
    """`clean` (no statement) · `cut` (cleanable) · `refused` (statement present)."""
    if not body or STATEMENT_MARKER not in body:
        return "clean"
    return "cut" if cut_body(body) else "refused"


def _connect(db, rw=False):
    conn = sqlite3.connect(str(db), timeout=30)
    conn.execute("PRAGMA busy_timeout=30000")
    if rw:
        conn.execute("PRAGMA journal_mode=WAL")
    return conn


def ensure_schema(conn):
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            doc_id      INTEGER PRIMARY KEY,
            old_len     INTEGER NOT NULL,
            new_len     INTEGER NOT NULL,
            removed_len INTEGER NOT NULL,
            old_body    TEXT NOT NULL,
            new_body    TEXT NOT NULL,
            repaired_at TEXT NOT NULL,
            reverted_at TEXT
        )""")
    conn.commit()


def in_nightly_window(now=None):
    now = now or datetime.now(timezone.utc)
    m = now.hour * 60 + now.minute
    return 5 * 60 + 30 <= m < 15 * 60


def run(db, apply=False, limit=0):
    """Scan `latepost` bodies, report, and (apply=True) write the clean cut."""
    conn = _connect(db)
    rows = conn.execute(
        "SELECT id, body_text_cn FROM documents WHERE site_key=? ORDER BY id", (SITE_KEY,)
    ).fetchall()
    tally = {"rows": len(rows), "clean": 0, "cut": 0, "refused": 0, "written": 0,
             "changed_since_scan": 0, "skipped": 0}
    stats = WriteRetryStats()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t0 = time.time()
    if apply:
        ensure_schema(conn)
    todo = []
    for doc_id, body in rows:
        st = classify(body)
        if st != "cut":
            tally[st] += 1
            continue
        tally["cut"] += 1
        todo.append((doc_id, body))
    if limit:
        todo = todo[:limit]
    if apply:
        for doc_id, old in todo:
            new = cut_body(old)
            before = conn.total_changes
            ok = write_with_retry(
                conn,
                "UPDATE documents SET body_text_cn=? WHERE id=? AND body_text_cn=?",
                (new, doc_id, old), stats=stats, what=f"latepost_cut id={doc_id}",
            )
            if not ok:
                tally["skipped"] += 1
                continue
            if conn.total_changes == before:
                tally["changed_since_scan"] += 1
                continue
            ok = write_with_retry(
                conn,
                f"INSERT INTO {TABLE} (doc_id, old_len, new_len, removed_len, old_body, "
                "new_body, repaired_at) VALUES (?,?,?,?,?,?,?)",
                (doc_id, len(old), len(new), len(old) - len(new), old, new, now),
                stats=stats, what=f"latepost_cut audit id={doc_id}",
            )
            if not ok:
                # Undo the body write in this transaction so the audit can't lag.
                conn.execute("UPDATE documents SET body_text_cn=? WHERE id=?", (old, doc_id))
                tally["skipped"] += 1
                continue
            tally["written"] += 1
            if tally["written"] % BATCH == 0:
                commit_with_retry(conn, stats=stats, what="latepost_cut batch")
                print(f"  …{tally['written']} written ({time.time() - t0:.0f}s)", flush=True)
        commit_with_retry(conn, stats=stats, what="latepost_cut final")
        conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
    conn.close()
    print(f"{'APPLIED' if apply else 'DRY RUN'}: {tally}")
    print(f"  removed {sum(len(b) - len(cut_body(b)) for _, b in todo):,} chars from "
          f"{len(todo)} bodies in {time.time() - t0:.0f}s")
    return tally, stats


def revert(db):
    conn = _connect(db)
    stats = WriteRetryStats()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        f"SELECT doc_id, old_body, new_body FROM {TABLE} WHERE reverted_at IS NULL "
        "ORDER BY doc_id DESC"
    ).fetchall()
    done = 0
    for doc_id, old, new in rows:
        before = conn.total_changes
        if not write_with_retry(
            conn, "UPDATE documents SET body_text_cn=? WHERE id=? AND body_text_cn=?",
            (old, doc_id, new), stats=stats, what=f"latepost revert id={doc_id}",
        ):
            continue
        if conn.total_changes == before:
            continue                                  # changed since; do not clobber
        write_with_retry(
            conn, f"UPDATE {TABLE} SET reverted_at=? WHERE doc_id=?", (now, doc_id), stats=stats,
        )
        done += 1
        if done % BATCH == 0:
            commit_with_retry(conn, stats=stats, what="latepost revert batch")
    commit_with_retry(conn, stats=stats, what="latepost revert final")
    conn.close()
    print(f"Reverted {done} of {len(rows)} audited repairs ({stats.skipped} skipped on lock).")
    return stats.skipped


def other_writers():
    import subprocess
    try:
        out = subprocess.run(["pgrep", "-af", r"python3? (-u )?scripts/merge_db\.py"],
                             capture_output=True, text=True).stdout
    except OSError:
        return []
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true", help="read-only report")
    g.add_argument("--apply", action="store_true", help="write the cuts + audit rows")
    g.add_argument("--revert", action="store_true", help="undo every audited repair")
    p.add_argument("--db", default=os.environ.get("SQLITE_PATH", str(ROOT / "documents.db")))
    p.add_argument("--limit", type=int, default=0, help="apply to at most N candidates")
    p.add_argument("--force", action="store_true", help="ignore the nightly lock and window")
    a = p.parse_args(argv)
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
    if a.revert:
        return 1 if revert(a.db) else 0
    tally, stats = run(a.db, apply=a.apply, limit=a.limit)
    if stats.skipped or tally["skipped"]:
        print(f"FAILED: {max(stats.skipped, tally['skipped'])} writes were not stored "
              "(DB locked). Re-run to finish.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
