# Finmedia body repair (2026-11-29/30)

Tool: `scripts/rnd/backfill/repair_finmedia_bodies.py` (tests:
`tests/test_repair_finmedia_bodies.py`). Audit: `finmedia_body_repairs`, reversible with
`--revert`.

## The problem

The finmedia `<p>`-density extractor has no notion of where a paragraph sits. Before
`body_cut` (2026-11-25) a yicai body opened with the share pop-up's instruction and ended with
the related rail's summaries of other articles; a tmtpost body ended with the comment-login
prompt, about twenty 快讯 ticker headlines and the licence footer. The crawlers skip URLs they
already hold, so nothing would ever repair the old rows.

## Selection is functional, not by date

* **With HTML** (the saved page if the file exists and is >= 2 KB, else a re-fetch): a stored
  line is *foreign* when it is not printed inside the article container `cut_html` returns
  (tags deleted, whitespace removed, substring test), or when the site's `para_drop` names it.
  Any foreign line = detected.
* **Without HTML**: per-site text signatures (tmtpost footer and comment prompt, yicai share
  line, chinanews 更多精彩内容/评论协议/经济新闻精选, sina site map) decide whether a fetch is
  worth spending.

## A write is a strict improvement or nothing

1. the new text is a CONTIGUOUS run of the stored lines (its first and last line may be the end
   or start of a stored line, where the uncut extractor had flattened the container boundary
   into one line), so it starts with the same article text and nothing in it is new;
2. it is shorter;
3. every removed piece is foreign, or is still present in the kept text (yicai's rail often
   repeats a sentence of the article it sits under);
4. no foreign line and no signature remains;
5. it holds >= 20 CJK. Below the crawl floor of 80 CJK the write is labelled `improve_short`:
   the crawler stores "" there because a thin result usually means extraction failed, which
   checks 1-3 rule out. These are one-sentence yicai flashes.

## Measurement (dry run, live DB, 2026-11-30 02:2x UTC)

Every site with a `body_cut` was scanned (17 sites, 7,489 rows with a body).

| site | rows | no HTML | detected | improve | improve_short | refused | restore |
|---|---:|---:|---:|---:|---:|---:|---:|
| yicai | 3,344 | 0 | 1,357 | 1,122 | 182 | 53 | 0 |
| tmtpost | 985 | 0 | 397 | 397 | 0 | 0 | 0 |
| chinanews | 704 | 230 | 4 | 4 | 0 | 0 | 242 |
| sina | 328 | 0 | 0 | 0 | 0 | 0 | 0 |
| 13 others | 2,128 | 1,094 | 0 | 0 | 0 | 0 | 0 |

* **yicai is 1,357, not the ~2,400 first estimated**: 1,987 of its 3,344 bodies are already
  clean (later crawls, and pages whose rail sits outside any `<p>`). Refusals: 37 below 20 CJK
  (pure chrome: the AI disclaimer + copyright line + a Vue template string, no article), 7 not
  contiguous, 3 would lose article text, 5 contamination remains (all five are short flashes
  that went through the long-line fallback; see the `_lines` defect below), 1 not shorter.
* **sina: 0.** All 328 rows were crawled on or after 2026-11-25 with `body_cut` in place.
* **chinanews: 4 contaminated, 242 truncated.** See the next section.
* Signatures fired on no row whose container prints them.

## A defect body_cut itself introduced (chinanews)

chinanews prints its last paragraph as `<p>…(完)<div class="adEditor">【编辑:何颖】` with no
`</p>`. The `body_cut` end marker is that `adEditor` div, so the cut left the last `<p>` open,
`_PARA` could not match it, and **the article's closing paragraph was silently dropped on 171
of 474 saved pages** (every other body_cut site: 0 changed). Fixed in `cut_html` by appending a
`</p>`, which can only pair with an open `<p>` after the last closed one, i.e. text inside the
container. The repair's one lengthening class, `restore`, gives those rows their paragraph back:
the stored lines must be the new body's opening run and every added line must be printed
inside the container. 230 chinanews rows have no saved HTML and the truncation leaves no text
trace, so they were re-fetched by explicit choice (`--refetch-site chinanews`): 0 fetch
failures, 72 restorable.

## Apply

Run on the live DB 2026-11-30, outside the nightly window, in two passes.

* **Pass 1 (02:33 UTC) was stopped by me after 600 writes**, because a `merge_db.py` from another
  session started four minutes into it and the two contended: 1 write was skipped on the lock.
  The cause was on my side as well as timing: the script held an open transaction across the
  chinanews re-fetches (commits every 100 writes, fetches in between), which is exactly the
  hold-time failure CLAUDE.md describes. Fixed before pass 2: it commits before every fetch and
  every 50 writes, and refuses to start while `merge_db.py` runs.
* **Pass 2 (03:01 UTC, after the merge exited)**: 1,347 written, 0 lock retries, 0 skipped,
  0 changed since the scan, 0 fetch failures, no host tripped. Exit 0. The row skipped in
  pass 1 (900209215) was written here.

| site | detected | repaired (improve) | repaired (improve_short) | restored | refused | failed |
|---|---:|---:|---:|---:|---:|---:|
| yicai | 1,357 | 1,122 | 182 | 0 | 53 | 0 |
| tmtpost | 397 | 397 | 0 | 0 | 0 | 0 |
| chinanews | 4 contaminated + 242 truncated | 4 | 0 | 242 (170 saved HTML, 72 re-fetched) | 0 | 0 |
| sina | 0 | 0 | 0 | 0 | 0 | 0 |
| **total** | | **1,523** | **182** | **242** | **53** | **0** |

1,947 rows changed; `finmedia_body_repairs` holds 1,947 rows on 1,947 distinct documents, and
the live body equals the audited `new_body` on all 1,947.

**Search index check.** Before the apply, `doc_search_seg_state` mismatched the live body length
on **0** rows. After it: **1,947**, all of them audited rows, and every audited document is in the
index. So Phase 2c will re-segment exactly the changed bodies (improve is strictly shorter and
restore strictly longer, so none can slip through as a same-length edit).

## Hand-check (15 random repaired rows per site, from the audit table)

Drawn with `ORDER BY random()` from the audit table after the apply; for each, the removed
head/tail was read against the new body's last sentence.

* **tmtpost, 15 / 15 correct.** Every new body ends on the article's own last sentence (four on
  the `（本文首发…钛媒体APP…）` sign-off); every removed tail is the comment-login prompt, 20+
  ticker headlines and the licence footer, and nothing else.
* **yicai improve, 15 / 15 correct.** Removed head is the two share-instruction lines on all 15;
  removed tail is 3-6 rail summaries of other articles (one row, 900207380, had a share head and
  no rail). One is worth naming: on 900212485 the rail opens with a quotation
  (`谭森表示：“我们更希望看到300亿美元对等降税…”`) that reads like article prose; the container
  test is what classified it, and the article's actual last paragraph (周汉民's quote) is kept.
* **yicai improve_short, 15 / 15 correct.** Each new body is a complete one-sentence flash
  (a company announcement, a price move, a Wind 涨停 tally) of 39-165 characters; the removed
  part is the share head or the AI disclaimer, plus the rail or the copyright line and a Vue
  template string.
* **chinanews restore, 15 / 15 correct.** The added text is in every case the article's closing
  paragraph (most ending `(完)`), a byline (`(总台央视记者 丁雅妮 刘柏煊)`,
  `占康 中青报·中青网记者 王璟瑄`), or the last 答 of a Q&A (900282600, a PBOC interest-rate
  rule). 7 of the 15 were re-fetched pages.
* **chinanews improve, 4 / 4 (all of them) correct.** Removed: 【编辑】 line, 更多精彩内容, the
  comment block and the 经济新闻精选 / video rails.

No row in the 64 examined lost article text or kept contamination.

## Found and NOT fixed: `_lines` eats the letter t

`crawlers/finmedia._lines` (the long-line fallback) is written with doubled backslashes inside
raw strings: `re.sub(r'[ \\t]+', ' ', …)` is the class {space, backslash, `t`}, and
`_TAGS.sub('\\n', …)` inserts a literal backslash-n. So every fallback body has each `t`
replaced by a space and a stray ` n` at each tag boundary: "Unsloth Desktop" is stored as
"Unslo h Desk op" (yicai 900262006). It fires only when the `<p>` pass is thin, i.e. short
flashes and the pages the fallback exists for (npc, nda). Not fixed here because correcting it
changes how the fallback splits lines for every site that uses it, which needs its own
measurement; the repair refuses these rows (`contamination_remains`) rather than write them.

## Follow-ups

* The next nightly re-derives citations, `ai_relevance`, `doc_len` and `doc_search_seg` from
  the changed bodies. A quick check after it: `doc_search_seg_state` mismatches back to 0.
* Fix `_lines` (above) with its own measurement, then re-run this tool: the 5
  `contamination_remains` yicai rows should become `improve_short`.
* 53 yicai rows are refused on purpose (37 hold no article at all). They are listed by status in
  the `--sample` output; nothing to do unless the fallback is fixed.
* Revert: `python3 scripts/rnd/backfill/repair_finmedia_bodies.py --revert` restores every
  audited row whose body is still the one written.
