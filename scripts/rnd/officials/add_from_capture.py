#!/usr/bin/env python3
"""Add or repair officials in a COPY of officials.db from a captured Baike text.

Why a capture and not `python3 -m crawlers.baike`: on 2026-11-30 baike.baidu.com
answered the crawler with HTTP 403 and a 百度安全验证 (security check) page from BOTH
the droplet and the Mac. The pages were read in an ordinary browser session instead,
and their paragraph text saved to a capture file:

    ### <name_cn>
    <url>
    TITLE <page title>
    SUMMARY <first paragraph>
    LATEST_REF <newest cited-source date, YYYY-MM-DD, or empty>
    <one paragraph line per line ...>

Every captured URL must be a row of data/officials/baike_overrides.csv, which
supplies the (name_cn, birth_year) key and whether the person is in the CC seed.
A seed person's row is UPDATED (same id, so overlaps and links keep pointing at
him); a non-seed person is INSERTED with cc_congresses '[]'.

`baike_html` for these rows is a REDUCED page, not Baike's HTML: one
`<div data-tag="paragraph">` per captured line plus the newest publishDate, behind
an HTML comment saying so. That is what `_extract_career_text` and
`compute_overlaps.page_freshness` read, so re-extraction and the overlap rule see
the same thing they would on a full page. Hand edits to the capture, if any, are
listed in the capture itself (dropped picture-caption fragments, zero-width chars).

The live officials table was created with `name_cn UNIQUE`, which cannot hold two
陈杰 (the 20th-CC alternate, b.1965, and the Shanghai vice mayor, b.1969). The table
is rebuilt once with uniqueness on (name_cn, birth_year), the key init_db() already
declares.

    python3 scripts/rnd/officials/add_from_capture.py --db COPY.db --capture CAPTURE.txt [--dry-run]
    python3 scripts/compute_overlaps.py --db COPY.db
"""
import argparse
import csv
import html as htmlmod
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from crawlers.baike import _CAREER_LINE  # noqa: E402
from crawlers.baike_career import parse_career_text  # noqa: E402

OVERRIDES = ROOT / "data" / "officials" / "baike_overrides.csv"


def read_capture(path):
    pages, cur = [], None
    for line in Path(path).read_text(encoding="utf-8").split("\n"):
        if line.startswith("### "):
            cur = {"name": line[4:].strip(), "lines": []}
            pages.append(cur)
        elif cur is None or not line.strip():
            continue
        elif "url" not in cur:
            cur["url"] = line.strip()
        elif line.startswith("TITLE "):
            cur["title"] = line[6:].strip()
        elif line.startswith("SUMMARY "):
            cur["summary"] = line[8:].strip()
        elif line.startswith("LATEST_REF"):
            cur["latest_ref"] = line[10:].strip() or None
        else:
            cur["lines"].append(line.strip())
    return pages


def reduced_html(page, fetched):
    paras = [page.get("summary") or ""] + page["lines"]
    body = "\n".join(f'<div data-tag="paragraph">{htmlmod.escape(p)}</div>' for p in paras if p)
    # Baike's own spelling, no space after the colon: page_freshness() matches it literally
    refs = (json.dumps([{"publishDate": page["latest_ref"]}], ensure_ascii=False, separators=(",", ":"))
            if page.get("latest_ref") else "[]")
    return (f"<!-- REDUCED page: paragraph text of {page['url']} read in a browser on {fetched};"
            f" not Baike's HTML (scripts/rnd/officials/add_from_capture.py) -->\n"
            f"<html><head><title>{htmlmod.escape(page.get('title') or '')}</title></head><body>\n"
            f"{body}\n<script>var refs={refs};</script></body></html>")


def career_text(page):
    return "\n".join(ln for ln in page["lines"] if _CAREER_LINE.match(ln) and len(ln) > 9)


def ensure_name_birth_key(conn):
    """Rebuild `officials` without `name_cn UNIQUE`; unique on (name_cn, birth_year)."""
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name='officials'").fetchone()[0]
    if not re.search(r"name_cn\s+TEXT\s+UNIQUE", sql):
        return False
    # Build the new table under a temporary name and rename IT: renaming the OLD table
    # would rewrite the FOREIGN KEY clauses of career_records / overlaps to point at it.
    cols = [r[1] for r in conn.execute("PRAGMA table_info(officials)")]
    new_sql = re.sub(r"name_cn\s+TEXT\s+UNIQUE", "name_cn TEXT", sql)
    conn.execute(re.sub(r"TABLE\s+officials\b", "TABLE officials_rebuild", new_sql, count=1))
    conn.execute(f"INSERT INTO officials_rebuild ({','.join(cols)}) SELECT {','.join(cols)} FROM officials")
    conn.execute("DROP TABLE officials")
    conn.execute("ALTER TABLE officials_rebuild RENAME TO officials")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_officials_name_birth ON officials(name_cn, birth_year)")
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True, help="a COPY of officials.db, never the live file")
    ap.add_argument("--capture", required=True)
    ap.add_argument("--fetched", default=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                    help="crawl_timestamp to store (the day the pages were read)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    with open(OVERRIDES, encoding="utf-8") as f:
        by_url = {r["baike_url"]: r for r in csv.DictReader(f)}
    pages = read_capture(a.capture)
    for p in pages:
        # a bare /item/<name> capture matches the ONE override pinned to /item/<name>/<lemma id>
        pinned = [u for u in by_url if u.startswith(p["url"] + "/")]
        if p["url"] not in by_url and len(pinned) == 1:
            p["url"] = pinned[0]
    missing = [p["url"] for p in pages if p["url"] not in by_url]
    if missing:
        sys.exit(f"captured URLs with no single override row (add them first): {missing}")

    conn = sqlite3.connect(a.db)
    conn.execute("PRAGMA busy_timeout=30000")
    rebuilt = ensure_name_birth_key(conn)
    print("officials table rebuilt with (name_cn, birth_year) key" if rebuilt else "key already (name_cn, birth_year)")
    for p in pages:
        ov = by_url[p["url"]]
        name, birth = ov["name_cn"], int(ov["birth_year"])
        if name != p["name"]:
            sys.exit(f"capture says {p['name']} but its URL belongs to {name}")
        if str(birth) not in (p.get("summary") or ""):
            sys.exit(f"{name}: birth year {birth} not in the captured summary; wrong person?")
        page_html, text = reduced_html(p, a.fetched), career_text(p)
        row = conn.execute("SELECT id FROM officials WHERE name_cn=? AND birth_year=?", (name, birth)).fetchone()
        if row:
            off = row[0]
            conn.execute("UPDATE officials SET baike_url=?, baike_html=?, baike_career_text=?, crawl_status='done',"
                         " crawl_timestamp=?, parse_status='done' WHERE id=?",
                         (p["url"], page_html, text, a.fetched, off))
            action = "updated"
        else:
            if ov["in_seed"] == "yes":
                sys.exit(f"{name} ({birth}) is marked in_seed but has no row")
            cur = conn.execute(
                "INSERT INTO officials (name_cn, birth_year, cc_congresses, is_politburo, is_psc, baike_url,"
                " baike_html, baike_career_text, crawl_status, crawl_timestamp, parse_status)"
                " VALUES (?, ?, '[]', 0, 0, ?, ?, ?, 'done', ?, 'done')",
                (name, birth, p["url"], page_html, text, a.fetched))
            off = cur.lastrowid
            action = "inserted"
        recs = parse_career_text(text)
        conn.execute("DELETE FROM career_records WHERE official_id=?", (off,))
        conn.executemany(
            "INSERT INTO career_records (official_id, position, organization, province, admin_level,"
            " start_year, start_month, end_year, end_month, raw_text) VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(off, r["position"], r["organization"], r["province"], r["admin_level"], r["start_year"],
              r["start_month"], r["end_year"], r["end_month"], r["raw_text"]) for r in recs])
        print(f"{action:8s} {off:5d} {name} ({birth}): {len(text.splitlines())} career lines -> {len(recs)} records")
    if a.dry_run:
        conn.rollback()
        print("dry run: rolled back")
    else:
        conn.commit()


if __name__ == "__main__":
    main()
