# Section triage, 2026-11-30

The `section_registry` built 2026-11-29 11:47 UTC reported 1,390 declared sections on 589
sites: **559 stale** (newest held document older than 45 days) and **259 "no docs
matched"**. This memo classifies all 818 into five causes, records what was fixed, and
introduces the discovery job that finds the sections no crawler declares.

Evidence labels: **[measured]** = counted on the live DB or probed from the droplet on
2026-11-30; **[inferred]** = follows from measured facts but not directly observed.

Method, so the next audit can repeat it:

1. Export the registry (`sqlite3 -readonly ... "select * from section_registry"`).
2. Profile every problem site from the covering indexes: stored `classify_main_name`
   values and URL families (host + first three path segments) with their newest dates.
3. Probe every problem section FROM THE DROPLET. govcms sections (575) with the
   crawler's own lister (`govcms._list_articles`, the datasource fallback, then up to six
   child directories as `_discover_sections` would); every other section with a URL in
   its config (243) by byte size, CJK count and the newest date on the page; the
   no-URL sections with their own crawler's lister where it was cheap (jiangsu, nda).
   A page under 3 KB or 50 CJK characters is a stub, never "reachable".
4. Assign one class per section by rule (`live newest <= held newest` is low-frequency;
   listed rows already held is a matching miss; listed rows newer and not held is a
   broken crawler), then hand-check each large group (below).

Scratch scripts lived in `/mnt/cg_work/section_triage/` on the droplet (deleted after).
The per-section table is `docs/working/section-triage-2026-11.csv`.

## 1. Counts per class [measured]

| class | was "no docs matched" | was "stale" | total |
|---|---:|---:|---:|
| 1a matching miss (we hold the docs, the rule missed) | 32 | 31 | 63 |
| 1b not attributable (crawler stores no section label) | 104 | 4 | 108 |
| 2 genuinely low-frequency (live newest = held newest) | 1 | 187 | 188 |
| 2 low-frequency, site unscheduled (npc) | 3 | 16 | 19 |
| 3 crawler broken | 45 | 107 | 152 |
| 3 configured but not scheduled | 21 | 28 | 49 |
| 4 blocked from the droplet | 31 | 158 | 189 |
| 5 dead on the source | 9 | 8 | 17 |
| inconclusive (rows listed but undated, JS list pages) | 6 | 9 | 15 |
| unprobed (no URL in config; hangzhou, hlj, sh) | 0 | 7 | 7 |
| deferred (gov / mofcom / ndrc / mee: the parallel press-section agent) | 7 | 4 | 11 |
| **total** | **259** | **559** | **818** |

Two thirds of the "no docs matched" alarms were not empty sections: 136 of 259 were
matching artefacts (1a + 1b). Two thirds of the stale sections were either truly slow
(203) or unreachable (158); the remaining 107 stale plus 45 empty were crawlers that had
quietly stopped.

## 2. Per crawler

| module | sections | dominant cause |
|---|---:|---|
| govcms | 575 | 166 low-frequency, 161 blocked (128 Chongqing), 138 broken (105 district sites starved by the dept-group cap), 48 matching |
| finmedia | 62 | 54 not attributable (list surfaces), 5 dead 404 surfaces, 3 unscheduled (caixin) |
| chinalawtranslate | 22 | not attributable (no category label), not scheduled |
| zhejiang | 22 | blocked (known; weekly probe) |
| npc | 19 | low-frequency + not scheduled; 3 were the shared-label bug |
| people | 17 | not attributable (every row labelled 媒体报道) |
| theory (cssn) | 12 | low-frequency: the nightly lists ~20 per section and all are held |
| ifeng | 9 | matching miss: channels are subdomains (fixed) |
| sz_invest | 9 | broken: https handshake failing since 2026-05-08 (fixed) |
| chinatax | 7 | inconclusive (JS list page; registry cannot see channel ids) |
| moe, tsinghua_aiig | 7, 5 | not attributable |
| suzhou | 5 | matching miss: the default run crawls only the superset 全部政策文件 |
| guancha | 3 | dead on source: channels renamed (fixed) |
| jiangsu | 3 | blocked: Jiasule challenge on three columns |
| mof | 1 | dead on source: 财政文告 is one compendium PDF per issue since 2024 |

## 3. Hand-checks per group

* **Chongqing (128 sections) [measured].** `curl` rc=28 on www.cq.gov.cn, fzggw, jw, cgj
  over http and https. Newest held dates: 23 of 41 Chongqing sites in 2026-09, none later.
* **Dept group starvation (105 sections) [measured].** The 2026-11-29 nightly started
  `govcms --group dept` at 07:42:43 and the next line ran at 08:12:43: exactly the 1800 s
  cap. 164 of 232 dept sites appear in the log; the 36 that never do are every bjd_,
  njd_, whd_, szd_, wxd_ and cqd_ site, all ordered after the Chongqing bureaus. Each dead
  Chongqing section cost about 80 s (three urllib retries at 20 s plus a curl_cffi try).
  This is the single biggest cause of staleness on the page, and it looked like 105
  separate stale sections.
* **Low-frequency (188) [measured].** Sampled 8 at random: all 规范性文件 / 规章 / 政策解读
  columns whose live listing's newest row equals our newest (e.g. fj_tjj gfxwj 2026-03-19,
  shandong col305158 2026-01-27). cssn confirmed by the crawler's own nightly log: every
  section's first ~20 rows "held".
* **Matching misses [measured].** jilin: 841 /yaowen/ documents all labelled /szyw/zwlb/.
  npc: crawler declares codes 222/230/270/290 all named 地方法规. ifeng: 1,872 ah.ifeng.com
  rows. nea tz/gg: all 24 and 33 listed rows held, labelled by 最新文件 (no URL rule can
  separate date-path URLs). suzhou: `crawl()` runs only `SECTIONS["all"]` by default.
* **Stub verdicts were checked before being called blocked.** mwr xzfg/slyw (394 B) are
  302s to /error.html, i.e. dead paths, not blocks; nea's 3.5 KB pages are datasource
  shells whose JSON lists fine; samr's 4.6 KB page is its ajax shell. Those were moved out
  of "blocked".

## 4. Fixes made

**Registry matching** (`scripts/build_section_registry.py`, tests in
`tests/test_section_registry.py`):

* shared credit, new column `docs_shared` (included in `docs`; `docs - docs_shared` is the
  primary count and still reconciles with the site): same-label sections, and the section
  a document's URL sits under when its label credited another one;
* label-path: a stored label that is itself a leaf path matches the configured root;
* subdomain: a one-segment section `/hlj/` matches `hlj.<host>`;
* `not attributable`: a zero section on a site whose stored labels name no section, when
  the section is a list surface (front page, feed, API) or nothing on the site matches by
  prefix. A site holding zero documents keeps "no docs matched".

Measured on the live DB with the new rules: **no docs matched 259 -> 152**, plus **88 not
attributable**, and 19 sections now carry documents (ifeng 9, npc 3, jilin, jinan,
liaoning, suihua, whd_wuchang, fj_jgswglj, most). Stale 559 -> 566 (sections that went from
"no docs" to a real, old newest date).

**Crawlers** (`tests/test_section_triage_fixes.py`):

* `govcms`: zone circuit breaker (`zone_of`, `_zfetch`): after 4 consecutive network
  failures on 2+ hosts of one zone, the zone is refused for the rest of the run, and the
  group prints the tripped zones. HTTP statuses never count (a 404 is a live host). Also
  `--only` (a subset of a group) and `--max-pages`. [inferred] The nightly dept group now
  finishes the 36 starved sites, at a cost of ~5 minutes for Chongqing instead of ~45.
* `sz_invest`: on curl rc=35 over https, retry over http and remember the host. Stored
  URLs keep https, so dedup against the 2,761 held rows is unchanged. `--db` added.
* `guancha`: SECTION_PAGES now the live channels (ZhengZhi, CaiJing, ChengShi, JunShi,
  WenHua); a page whose length is within 1% of this run's homepage is a fallback. Verified
  from the droplet: the old three return 0 links (fallback), the new five 50-75 each.

**Not fixed, recorded in `data/known_missing_sections.yaml`**: Chongqing, jiangsu columns,
fgw 新闻动态 (403 over http; the other fgw columns and lg.gov.cn now crawl over http); mof 财政文告, xinhua zywj, mwr/moj/ncha/hunan moved paths,
jl_kjt/jl_jldrc/fj_qb/hn_sthjt 404s, jjckb/eeo/szhgh 404 surfaces (dead or moved); the 16
city2 homepage seeds and ~20 configured paths that parse to 0 rows (Hanweb jpage, Fujian
信息公开 lists); the timing-out / 403 unscheduled portals.

## 5. Backfills (separate DBs, not merged)

Each was seeded with the site's already-held URLs (placeholder bodies) so the crawler
skipped them; `merge_db.py` skips every URL the target holds, so only new rows can land.
Raw HTML was not written (`SKIP_RAW_HTML=1`) to avoid ids that `merge_db` remaps.

| file | sites | new rows | with body |
|---|---|---:|---:|
| `/mnt/cg_work/section_triage/documents_triage_dept_districts.db` | 30 of the 34 starved district sites yielded (`--deep --max-pages 5`) | 2,571 | 2,104 |
| `/mnt/cg_work/section_triage/documents_triage_sz_invest.db` | sz_invest (http fallback), 8 of 9 sections (all but fgw 新闻动态) | 725 | 624 |

Seeds are rows with `crawl_timestamp='seed'`. Checked before handing over: none of the new
rows' URLs is in documents.db under either scheme. Dates run 2012-12-31 to 2026-11-30 (the
deep walk also reached archive pages never held), so not all of it is post-September
catch-up.

**The breaker, live [measured]:** `--group dept --only` eight cq_ sites tripped the
cq.gov.cn zone 2.5 minutes in and finished all eight in 4 min 47 s; fetches already in
flight at the trip still ran to their timeout. Before, the 40 Chongqing bureaus consumed the
rest of the 1800 s cap.

## 6. Discovery job

`scripts/discover_sections.py` (tests `tests/test_discover_sections.py`), weekly on
Sundays in Phase 2c. For each central site and provincial portal (97 sites) it fetches the
homepage plus up to three 政务公开 / 新闻发布 landings, normalizes nav links to the
registry's (host, directory) key, and diffs against declared sections, held URL families,
the known-missing YAML and a chrome list. Final dry run [measured]: 97 sites in 211 s, 14
stub/error homepages, 4,725 candidates: 319 declared, 93 held, 515 ignored, **3,798 new**,
of which 699 rank >= 3 (instrument / enforcement / release words). The page shows the ranked
ones; the table keeps all of them.

`new` is a candidate list, not a defect count: portals link every 专题 and service. Read it
ranked.

Top 20 worth adding, hand-picked from the 699 ranked candidates (central only; the gov /
mofcom / miit / ndrc / mee press items are the parallel agent's and left out):

| site | column | URL |
|---|---|---|
| cac | 政策法规 tree (行政法规 / 部门规章 / 规范性文件 / 政策文件 / 政策解读) | https://www.cac.gov.cn/wxzw/zcfg/A093703index_1.htm |
| csrc | 稽查执法 | http://www.csrc.gov.cn/csrc/c100200/common_list.shtml |
| csrc | 新闻发布 | http://www.csrc.gov.cn/csrc/xwfb/index.shtml |
| samr | 行政处罚决定 | https://www.samr.gov.cn/zw/xzcfjd/index.html |
| chinatax | 税案通报 | https://www.chinatax.gov.cn/chinatax/n810219/c102025/common_listwyc.html |
| chinatax | 新闻发布会 | https://www.chinatax.gov.cn/chinatax/n810219/n1865308/common_xwfb_list.html |
| npc_dbgz | 法律草案征求意见 | http://www.npc.gov.cn/flcaw/ |
| npc_dbgz | 执法检查 | http://www.npc.gov.cn/c2/c184/c722/ |
| npc_dbgz | 新闻发布会 | http://www.npc.gov.cn/c2/c12834/ |
| moj | 行政法规 / 部门规章 / 立法意见征集 (the live paths; the configured /pub/sfbgw/ ones are 130 B stubs) | http://www.moj.gov.cn/flfggz/flfggzxzfg/ |
| mwr | 行政法规和法规性文件 + 通知公告 + 政策解读 (replace the dead /zw/zcfg/xzfg/) | http://www.mwr.gov.cn/zw/zcfg/xzfghfgxwj/ |
| mara | 通知公告 (公告 / 通知) | https://www.moa.gov.cn/gk/tzgg_1/ |
| mara | 规章 | https://www.moa.gov.cn/gk/nyncbgzk/ |
| nhsa | 政策法规 / 政策解读 / 通知公告 | https://www.nhsa.gov.cn/col/col104/index.html |
| safe | 政策法规解读 | https://www.safe.gov.cn/safe/zcfgjd/index.html |
| mct | 政府信息公开 公告 / 通知 / 通报 / 批复 | https://zwgk.mct.gov.cn/zfxxgkml/503/507/index_3081.html |
| mem | 行政执法公示 | https://www.mem.gov.cn/fw/xzzfgs/ |
| ncha | 通知公告 / 政策解读 (replace dead col2318 / col2096) | http://www.ncha.gov.cn/col/col2237/index.html |
| sasac | 新闻发布 | http://www.sasac.gov.cn/n2588025/index.html |
| mfa | 条约文件 | https://www.mfa.gov.cn/web/ziliao_674904/tytj_674911/ |

None of these was probed with `probe_section.py` when listed. They were probed and acted on
the same day; see §6a.

## 6a. The top 20, probed and acted on (2026-11-30)

Every row was probed from the droplet with `scripts/rnd/discovery/probe_section.py` against
the live DB (read-only), or with the owning crawler's own parser where govcms cannot read the
list. Backfills went to one scratch DB per section under `/mnt/cg_work/discovered/` from a
separate checkout, with `SKIP_RAW_HTML=1` (merge_db.py remaps ids but copies
`raw_html_path`, so saved HTML would have become dangling pointers). Nothing was written to
`documents.db`; the lead merges. Parsing pinned in `tests/test_discovered_sections.py`.

| site | column | probe: rows / held / bodies | verdict | scratch DB: rows (with body) |
|---|---|---|---|---|
| csrc | 稽查执法 c100200 | 18 per page x 19 / 0 / 4 chars via govcms, 239-493 via the new extractor | **added** (`csrc.SECTIONS jczf`) | csrc_jczf.db: 340 (340), 2006-2026 |
| csrc | 新闻发布会 c100029 | 18 x 19 / 5 / 4.5-13.5k | **added** (`xwfbh`; closed series, newest 2024-04-12) | csrc_xwfbh.db: 327 (327), 2013-2024 |
| csrc | 证监会要闻 c100028 | 12 pages, newest 2021-12-10; live list is script-loaded, 23/24 of its rows held | rejected (stale) | - |
| samr | 行政处罚决定 | 58 / 0 / 130-470 (notice; 决定书 is a PDF attachment) | **added** (`samr.SECTIONS xzcfjd`) | samr_xzcfjd.db: 58 (58). The whole column, not ~1,000 |
| chinatax | 税案通报 | 20 per page x 58 / 0 / 1.9-2.8k | **added** (`chinatax.NEWS_CHANNELS sabg`) | chinatax_sabg.db: 400 (400), newest 20 pages, 2024-05 to 2026-10 |
| chinatax | 新闻发布会 | 4 pages / 0 / 9-13k | **added** (`xwfbh`) | chinatax_xwfbh.db: 63 (63), the whole column |
| npc_dbgz | 法律草案征求意见 | govcms 0 rows (jQuery shell); JSON API 5 open + 394 closed | **added** (new `crawlers/npc_flcaw.py`) | npc_flcaw.db: 399 (233). No 草案说明 in the API before 2019: 0 of 159 pre-2019 drafts carry one, 233 of 240 since |
| npc_dbgz | 执法检查 c722 | 30 / 0 / 314-1.7k | **added** (govcms section) | 329 (329), 2022-2026 |
| npc_dbgz | 新闻发布会 c12834 | 0 rows: external 直播 links + /wszb/ mini-sites | rejected → YAML `missing` | - |
| moj | 行政法规 | 130 B page is a JS redirect to the xzfg.moj.gov.cn search app (not a WAF stub) | rejected → YAML `missing`; replaced by 部门规章 | - |
| moj | 部门规章 /flfggz/flfggzbmgz/ | 12 / 2 / 3.3-7.5k | **added** (base_url → https) | 112 (109), 2018-2026 |
| moj | 立法意见征集, 要闻 | 12/12 and 11/12 held under /pub/sfbgw/ | already working, kept | - |
| mwr | 行政法规和法规性文件 / 通知公示 / 政策解读 / 水利要闻 | 23 / 25 / 9 / 25, all 0 held | **added**, dead xzfg + slzx/slyw removed | 23 (23) / 264 (263) / 117 (117) / 275 (274) |
| mara | 通知公告 / 规章库 | 20 / 5 and 16 / 0 | **added** | 20 (20) / 147 (147) |
| nhsa | col104 | 45 / **45** held | already crawled by `trs` | - |
| cac | 政策法规 tree | HTML lists 0 (script); JsonList A093703 aggregates A09370301-07, every row held | already crawled | - |
| safe | 政策法规解读 | 20 / 0 / 542-2.3k | **added** | 20 (20) |
| mct | zwgk 信息公开 503/507 | 15 / 3 / 0-42 until the body container fix, then 88-362 | **added** (absolute-URL section) | 15 (15) |
| mct | /whzx/ggtz/ (configured) | 0 rows | YAML `broken`, unchanged | - |
| mem | 行政执法公示 | 5 / 1 / 1-5k | **added** (a list page, not a case register) | 5 (4) |
| ncha | 政策解读 col1961 / 部门规章 col2406 / 规范性文件 col2407 | 0 rows until the unescape retry; then 60 / 10 / 56, 0 held | **added**, dead col2318 / col2096 removed | 60 (54) / 10 (10) / 56 (56). col1961 holds 131; Hanweb paging is dataproxy, so index_N reached page 1 only |
| sasac | 新闻发布 n2588119 | 33 / 3 / 750-950 | **added** (a news column, not transcripts) | 33 (31) |
| mfa | 条约文件 | tytj_674911 is an 810 B JS redirect; tyfg_674913 lists 59 / 19 held | **added** | govcms_mfa_tyfg_674913.db: 424 (422), 1952-2026 (83 with body before the News_Body_Txt_A fix) |

Scratch DB paths are `/mnt/cg_work/discovered/<name>`; govcms ones are
`govcms_<site>_<section-slug>.db`.

**Parser changes this needed (all regression-pinned):**

* `govcms._list_articles` retries a ZERO-row page entity-unescaped, with single-quoted
  hrefs normalized. ncha prints its Hanweb recordset as `&lt;a href=&quot;…` and col1961
  single-quotes the href. Pages that parsed before are untouched (test asserts equality with
  `_list_articles_raw`). The YAML's `al` row names other Hanweb `/col/colN/` lists that parse
  to 0 rows (js_jtyst, js_nynct, …); this retry may recover some of them. Unchecked.
* `govcms._BODY_CONTAINERS` + mct `gsj_htmlcon_bot` (its `id="Zoom"` is only the attachment
  list), mwr `gknb_content` and mfa `News_Body_Txt_A` (last in the list). The latter two hold
  UPPERCASE `<P>`, which the case-sensitive `<p>`-scoring fallback cannot see: 14 of 23 mwr
  statute rows and 341 of 424 mfa treaty rows were bodiless before. **Already-held rows have
  the same defect:** 19 mwr `/zwgk/gknr/` rows and 15 mfa rows in `documents.db` are bodiless;
  `backfill_from_html.py` can recover those whose raw HTML exists.
* csrc column articles: `_column_body_of` reads `div.detail-news`.
* chinatax www answers the C3VK shell under load (first run: 17 of 20 bodiless, page 2
  empty), so the news walker goes through `_Session`.

**Scheduling.** Every site was already in `daily_sync.sh`; the bare `csrc` and `chinatax`
runs now also walk their new columns to 2 pages. One new line: `npc_flcaw` (300 s cap).

## 7. Open

* The registry cannot attribute chinatax (JS lists keyed by channel id) or nea's date-path
  URLs; both would need the crawler to store the section label it crawled.
* suzhou's channel sections are declared but never walked by default; either drop them from
  SECTIONS or run them.
* bjd_xicheng backfill rows mostly lack bodies (1 of 29): its article template is not
  extracted. Unchecked.
