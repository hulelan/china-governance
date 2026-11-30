"""Compute overlaps between CCP officials: same body, overlapping tenure.

`career_records.organization` is a canonical key written by
`crawlers/baike_career.py` (北京市委, 北京市政府, 清华大学, 中央组织部 …), one row per
held post, so two officials overlap when they hold a row with the SAME key over
intersecting months. A multi-post entry ("中央政治局委员，北京市委书记") therefore
pairs its holder with colleagues in each body, not only the first one named.

Rules
- Each official's rows in one body are merged into a union of month intervals
  first, so three consecutive rows (2017.05-2017.06, 2017.06-2018.01,
  2018.01-2022.10) give ONE overlap row per colleague, not three.
- Year-only dates sit mid-year (month 6); a same-year entry counts 6 months.
- A post with no end (end_year NULL: "2022.10-", "至今", or a last narrative
  "1975年1月，当选…") runs to the crawl date when the bio gives EVIDENCE it is
  current (`current_flags`, added 2026-11-30):
    1. it sits on the official's LAST dated career line (no row of that
       official, in any body, starts later, so nothing supersedes it),
    2. the line is written as an explicit open range ("2020.07-", "2018.09--",
       "2023年至今"), not a point-in-time narrative ("2021年10月，任…"), which
       records an event and says nothing about whether the post is still held,
    3. the line carries no end of its own ("（至2022年12月）", "（2022.07免）",
       卸任 / 离任 / 退休), which pages often append to the open range,
    4. it began at most CURRENT_MAX_MONTHS (10 years, two terms) before the crawl
       and the holder is at most CURRENT_MAX_AGE at the crawl (birth year known),
    5. the PAGE IS MAINTAINED: its newest cited source ("publishDate" in the
       reference list) is at most FRESH_MAX_MONTHS before the crawl. Hand-checked
       2026-11-30 on the 30 officials conditions 1-4 alone would extend: the
       stale ones (王作安, 王安顺, 江泽林, 王晓初, 余欣荣: all left the post years
       before the crawl) cite nothing recent or nothing at all, while 龚正's page
       cites a 2024-12 report of the Shanghai government's division of work.
       This drops some true positives (齐玉, 王文涛, 慎海雄: pages not maintained)
       back to the conservative cap below, which is the side to err on.
  Without that evidence the old conservative rule stands: a post begun within
  5 years of the crawl runs to it; an older one counts 2 years (the page of a
  long-retired official often stops on an open line nobody updated). The rule
  this replaced capped 龚正's 2020.07- 上海市长 at 2022.07, so 陈吉宁 (上海市委书记
  from 2022.10) and 龚正 never overlapped in Shanghai.
- Rows of one official in one body that are at most 2 months apart are one tenure.
- An overlap shorter than 6 months is kept only when both sides carry month-
  precise dates. With year-only or unknown-end dates a short overlap is usually
  a predecessor and successor touching (王安顺 left 北京市政府 2016.10, 蔡奇's
  "2016-2017年" row sits at mid-2016), not two people serving together.
- Mass bodies are not a workplace. Membership of 中央委员会 / 全国人大 / 全国政协 /
  a military service as a whole pairs hundreds of people who never worked
  together, so those keys count only for their leadership posts.

Usage:
    python3 scripts/compute_overlaps.py --db COPY.db            # compute and save
    python3 scripts/compute_overlaps.py --db COPY.db --dry-run  # preview
    python3 scripts/compute_overlaps.py --stats                 # overlap stats
"""

import argparse
import re
import sqlite3
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DB_PATH = Path(__file__).parent.parent / "officials.db"

OPEN_ENDED_CAP_MONTHS = 60       # a post begun within this of the crawl is "current"
CURRENT_MAX_MONTHS = 120         # evidence of currency: an open LAST line begun within this
CURRENT_MAX_AGE = 70             # ... held by someone no older than this at the crawl
FRESH_MAX_MONTHS = 24            # ... on a page citing a source this recent
_OWN_END = re.compile(r"(?:至|到)\s*\d{4}|\d{4}(?:[.年]\d{1,2}月?)?\s*免|免职|卸任|离任|退休|去世|逝世")
_PUBLISH = re.compile(r'"publishDate":"(\d{4})-(\d{2})')


def page_freshness(html):
    """Newest cited-source month on a stored Baike page (year*12+month), or None."""
    ms = [int(y) * 12 + int(m) for y, m in _PUBLISH.findall(html or "")]
    return max(ms) if ms else None
UNKNOWN_END_MONTHS = 24          # otherwise the end is unknown: assume two years
MERGE_GAP_MONTHS = 2
MIN_FUZZY_OVERLAP = 6
MIN_KEY_LEN = 3

# body -> titles that count. A body listed here pairs only its leadership.
_LEAD = r"主席|委员长|秘书长|书记|主任|司令|政治委员|政委|参谋长|部长|院长|校长"
MASS_BODIES = {
    "中央委员会": None,                       # never: every official here is a member
    "全国人大": _LEAD,
    "全国人大常委会": _LEAD,
    "全国政协": _LEAD,
    "中央顾问委员会": _LEAD,
    "中央纪委": _LEAD + r"|常委",
    "陆军": _LEAD, "空军": _LEAD, "海军": _LEAD, "火箭军": _LEAD, "第二炮兵": _LEAD, "武警": _LEAD,
    "武警部队": _LEAD, "八路军": _LEAD, "新四军": _LEAD, "红军": _LEAD, "志愿军": _LEAD,
    "中国人民志愿军": _LEAD, "中国工农红军": _LEAD, "工农红军": _LEAD,
    "中国科学院": _LEAD, "中国工程院": _LEAD, "共青团中央": _LEAD,
}


def counts_for_overlap(org, position):
    """False for a row that is membership of a mass body rather than a shared workplace."""
    if not org or len(org) < MIN_KEY_LEN:
        return False
    if org in MASS_BODIES:
        pat = MASS_BODIES[org]
        return bool(pat and re.search(pat, position or ""))
    return True


def to_interval(sy, sm, ey, em, as_of, current=False):
    """(start, end, fuzzy) in months since year 0, end exclusive; None if unusable.

    fuzzy = an endpoint is year-only or the end is unknown.
    current = the bio gives evidence this open post is still held (`current_flags`).
    """
    if sy is None:
        return None
    start = sy * 12 + (sm or 6)
    fuzzy = sm is None
    if ey is None:
        fuzzy = True
        if (current and start < as_of) or start + OPEN_ENDED_CAP_MONTHS >= as_of:
            end = as_of
        else:
            end = start + UNKNOWN_END_MONTHS
    else:
        end = ey * 12 + (em or 6)
        fuzzy = fuzzy or em is None
        if end <= start and ey == sy and (sm is None or em is None):
            end = start + 6            # "2017-2017年": some part of that year
    if end <= start:
        end = start + 1
    return start, end, fuzzy


def merge(intervals):
    out = []
    for s, e, fuzzy in sorted(intervals):
        if out and s <= out[-1][1] + MERGE_GAP_MONTHS:
            out[-1][1] = max(out[-1][1], e)
            out[-1][2] = out[-1][2] or fuzzy
        else:
            out.append([s, e, fuzzy])
    return out


def intersect(a, b):
    """Intersections of two merged interval lists."""
    out, i, j = [], 0, 0
    while i < len(a) and j < len(b):
        s, e = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if e > s and (e - s >= MIN_FUZZY_OVERLAP or not (a[i][2] or b[j][2])):
            out.append((s, e))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return out


def _year(months):
    """Calendar year of a month index built as year*12 + month (month 1-12)."""
    return (months - 1) // 12


def _ts_months(ts):
    m = re.match(r"(\d{4})-(\d{2})", ts or "")
    return int(m.group(1)) * 12 + int(m.group(2)) if m else None


def crawl_as_of(conn):
    row = conn.execute("SELECT MAX(crawl_timestamp) FROM officials").fetchone()
    return _ts_months(row[0] if row else None) or 2026 * 12 + 4


def crawl_as_of_by_official(conn):
    """Each bio speaks for the day it was crawled, not for the newest crawl in the file.

    Adding a handful of officials crawled in November must not move the "crawl
    date" of 2,000 bios read in April (which would stretch every open post by
    seven months).
    """
    return {i: m for i, ts in conn.execute("SELECT id, crawl_timestamp FROM officials")
            if (m := _ts_months(ts))}


def _start(sy, sm):
    return sy * 12 + (sm or 6)


def current_flags(rows, birth_years, as_of, as_of_by=None, fresh_by=None):
    """One bool per row: is this an open post the bio shows as still held?

    rows: (official_id, sy, sm, ey, em, raw_text). birth_years: {official_id: year}.
    as_of_by: {official_id: crawl month}, overriding `as_of` per bio.
    fresh_by: {official_id: newest cited-source month} (`page_freshness`).
    See the module docstring for the five conditions.
    """
    from crawlers.baike_career import split_date_prefix
    last = {}
    for off, sy, sm, _ey, _em, _raw in rows:
        if sy is not None:
            last[off] = max(last.get(off, 0), _start(sy, sm))
    flags = []
    for off, sy, sm, ey, _em, raw in rows:
        ok = False
        if sy is not None and ey is None and _start(sy, sm) == last[off]:
            p = split_date_prefix((raw or "").strip())
            by = birth_years.get(off)
            ao = (as_of_by or {}).get(off, as_of)
            fresh = (fresh_by or {}).get(off)
            ok = bool(p and p[4] and p[0] == sy and not _OWN_END.search(p[6])
                      and 0 <= ao - _start(sy, sm) <= CURRENT_MAX_MONTHS
                      and by and ao // 12 - by <= CURRENT_MAX_AGE
                      and fresh and ao - fresh <= FRESH_MAX_MONTHS)
        flags.append(ok)
    return flags


def find_overlaps(rows, as_of, as_of_by=None):
    """rows: (official_id, organization, position, province, sy, sm, ey, em[, current]).

    The optional 9th field marks an open post the bio shows as still held
    (`current_flags`); it then runs to `as_of` however long ago it began.
    as_of_by: {official_id: crawl month}, overriding `as_of` per bio.

    Returns [(off_a, off_b, organization, province, start_year, end_year, months)],
    off_a < off_b, one row per contiguous shared period in one body.
    """
    by_org = defaultdict(lambda: defaultdict(list))
    prov = defaultdict(set)
    for row in rows:
        off_id, org, pos, province, sy, sm, ey, em = row[:8]
        if not counts_for_overlap(org, pos):
            continue
        iv = to_interval(sy, sm, ey, em, (as_of_by or {}).get(off_id, as_of),
                         current=len(row) > 8 and bool(row[8]))
        if iv is None:
            continue
        by_org[org][off_id].append(iv)
        prov[org].add(province)

    found = []
    for org, members in by_org.items():
        if len(members) < 2:
            continue
        merged = {off: merge(ivs) for off, ivs in members.items()}
        province = next(iter(prov[org])) if len(prov[org]) == 1 else None
        for a, b in combinations(sorted(merged), 2):
            for s, e in intersect(merged[a], merged[b]):
                found.append((a, b, org, province, _year(s), _year(e), e - s))
    return found


def compute_overlaps(conn, dry_run=False):
    raw = conn.execute("""
        SELECT official_id, organization, position, province,
               start_year, start_month, end_year, end_month, raw_text
        FROM career_records
        WHERE start_year IS NOT NULL
    """).fetchall()
    print(f"Loaded {len(raw)} career records")
    as_of, as_of_by = crawl_as_of(conn), crawl_as_of_by_official(conn)
    births = {i: int(b) for i, b in conn.execute("SELECT id, birth_year FROM officials")
              if str(b or "").isdigit()}
    fresh = {i: m for i, h in conn.execute("SELECT id, baike_html FROM officials WHERE baike_html != ''")
             if (m := page_freshness(h))}
    flags = current_flags([(r[0], r[4], r[5], r[6], r[7], r[8]) for r in raw], births, as_of, as_of_by, fresh)
    rows = [r[:8] + (f,) for r, f in zip(raw, flags)]
    print(f"Open posts shown as current by the bio: {sum(flags)}")
    found = find_overlaps(rows, as_of, as_of_by)
    print(f"Found {len(found)} overlap records")

    if dry_run:
        names = dict(conn.execute("SELECT id, name_cn FROM officials"))
        print("\nTop 10 longest overlaps:")
        for a, b, org, _prov, sy, ey, months in sorted(found, key=lambda x: -x[6])[:10]:
            print(f"  {names[a]} ↔ {names[b]} | {org} | {sy}-{ey} ({months} months)")
        return found

    print("Saving to overlaps table...")
    conn.execute("DELETE FROM overlaps")
    conn.executemany(
        """INSERT OR IGNORE INTO overlaps
           (official_a, official_b, organization, province,
            overlap_start_year, overlap_end_year, overlap_months)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        found,
    )
    conn.commit()
    print(f"Saved {conn.execute('SELECT COUNT(*) FROM overlaps').fetchone()[0]} overlap records")
    return found


def show_stats(conn):
    """Show overlap statistics."""
    total = conn.execute("SELECT COUNT(*) FROM overlaps").fetchone()[0]
    print(f"Total overlap records: {total}")
    connected = conn.execute(
        "SELECT COUNT(*) FROM (SELECT official_a AS o FROM overlaps UNION SELECT official_b FROM overlaps)"
    ).fetchone()[0]
    officials = conn.execute("SELECT COUNT(*) FROM officials").fetchone()[0]
    print(f"Officials with at least one overlap: {connected} of {officials}")

    print("\nTop 10 bodies by overlap count:")
    for loc, n in conn.execute("""
        SELECT COALESCE(organization, province) AS loc, COUNT(*)
        FROM overlaps GROUP BY loc ORDER BY 2 DESC LIMIT 10
    """):
        print(f"  {loc}: {n}")

    print("\nTop 10 longest overlaps:")
    for row in conn.execute("""
        SELECT a.name_cn, b.name_cn, COALESCE(o.organization, o.province),
               o.overlap_start_year, o.overlap_end_year, o.overlap_months
        FROM overlaps o
        JOIN officials a ON a.id = o.official_a
        JOIN officials b ON b.id = o.official_b
        ORDER BY o.overlap_months DESC LIMIT 10
    """):
        print(f"  {row[0]} ↔ {row[1]} | {row[2]} | {row[3]}-{row[4]} ({row[5]} months)")


def main():
    parser = argparse.ArgumentParser(description="Compute CCP official career overlaps")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--db", help="officials.db to work on (default: repo officials.db). "
                                     "Rebuild a COPY, never the file the web app is reading.")
    args = parser.parse_args()

    conn = sqlite3.connect(str(args.db or DB_PATH))
    conn.execute("PRAGMA busy_timeout=30000")
    if args.stats:
        show_stats(conn)
    else:
        compute_overlaps(conn, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
