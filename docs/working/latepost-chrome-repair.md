# LatePost body repair: NetEase page chrome (2026-12-22)

Tool: `scripts/rnd/backfill/repair_latepost_bodies.py` (tests:
`tests/test_repair_latepost_bodies.py`). Audit: `latepost_body_repairs`, reversible with
`--revert`.

## The problem

`crawlers/latepost.py` reads the article from 163.com's `post_body` container. That container
also holds NetEase's own page furniture *after* the article:

* a `<div class="post_statement">` with the 特别声明 and its English Notice;
* a 阅读下一篇 / 相关推荐 / 热点推荐 rail;
* the comment widget's inline `<script>` (`Tie.init`, `isShowComments`).

The extractor's end-marker list matched none of these (the classes it looked for are no longer
in this template), so `body_text_cn` stored article text followed by site text. This is the
sidebar behind the 2026-11-12 note that 207 of 408 LatePost bodies carried other outlets'
headlines. The 2026-12-14 check on the 王若宸 interview found the same thing at the tail.

Measured on the live database at 2026-12-22 11:20 UTC (476 LatePost rows):

| | rows | chars |
|---|---:|---:|
| latepost bodies | 476 | 4,023,420 |
| carry 特别声明 / Notice | 476 | |
| carry 阅读下一篇 / 下载网易新闻客户端 | 275 | |
| carry Tie.init script text | 115 | |
| removed by the cut | 476 | 673,386 (16.7%) |

After the cut: 3,350,034 chars. The shortest remaining body is 234 chars; no cut leaves a
residual chrome signature.

## Forward fix: the crawler

`crawlers/latepost.py`:

* `'<div class="post_statement'` is now an HTML end marker, so the container slice stops
  before the statement (and everything after it).
* after HTML stripping, the text is also cut at `特别声明：以上内容` (or the English
  `Notice: The content above`) if the class is ever renamed. The full marker is searched —
  not the bare word 特别声明 — so article prose using the term is not touched.

Tests: `tests/test_latepost_chrome.py` (a page shaped like the saved one; the statement text
backstop; an article that mentions 特别声明 is not cut; title/date still extract).

## Repair: the rows already stored

A crawler skip means an existing URL is never re-fetched, so the stored rows need a one-off
pass. Selection is by CONTENT, not date:

1. the body contains the full statement marker;
2. `cut_body()` takes the prefix before that marker, rstrips it, and requires:
   length >= 200, the Notice text is in the removed suffix, the new text is a prefix of the
   old body, and no chrome signature remains in it;
3. everything else is `clean` (no statement) or `refused` (statement present but the cut is
   not provably safe) and left alone.

On the 476 live rows: 476 cut, 0 refused, 0 clean. 673,386 chars removed.

Audit table `latepost_body_repairs(doc_id, old_len, new_len, removed_len, old_body, new_body,
repaired_at, reverted_at)`. Every UPDATE is `WHERE id=? AND body_text_cn=?`; a row changed
since the scan is skipped. `--revert` restores audited rows only when the body still equals
what was written.

Guard: refuses while `/tmp/china-governance-daily-sync.lock.d` exists or inside the nightly
window (05:30-15:00 UTC) unless `--force`. Writes use base retry helpers; commit every 50 rows;
exit 1 on a skipped lock write.

```bash
python3 scripts/rnd/backfill/repair_latepost_bodies.py --dry-run
python3 scripts/rnd/backfill/repair_latepost_bodies.py --apply
python3 scripts/rnd/backfill/repair_latepost_bodies.py --revert
```

After --apply: `doc_search` is trigger-synced; `doc_search_seg` re-segments the changed ids
by the `doc_search_seg_state` body_len fingerprint in the next nightly Phase 2c.
