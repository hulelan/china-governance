# CLAUDE.md — Operational Guide

## What This Project Is

Chinese government document corpus + web app. Crawls policy documents from central (State Council, NDRC, MOF, MEE) through provincial (Guangdong) to municipal (Shenzhen + 16 other Guangdong cities) and district level. Live at [chinagovernance.com](https://www.chinagovernance.com).

## Current Corpus (April 2026)

- **135,480 documents**, 62 sites, 93% body text coverage (126,027 with body)
- **Algorithmic scoring** on all docs: citation_rank (PageRank-like), algo_doc_type (19 types from regex), ai_relevance (0-1 keyword density). 195 high-AI docs, 2,627 medium+, 12,102 with inbound citations.
- **24k classified (v2 prompt)** with doc_type, policy_significance, references_json; ~109k have v1 fields (title_en/summary_en/importance)
- Shenzhen (municipal + 9 districts + 13 departments + investment portal), Guangdong Province, 16 other Guangdong cities
- Central: State Council, NDRC, MOF, MEE, CAC, NDA, SIC, SAMR, MOFCOM, MIIT, MOST
- Provinces: Beijing (1,801), Shanghai (3,830), Jiangsu (1,048), Heilongjiang (2,265), Chongqing (697), Zhejiang (70)
- Municipalities: Wuhan (999), Suzhou (4,841), Hangzhou (new)
- Media: Xinhua (1,504), People's Daily (1,102), Phoenix/凤凰网 (180, incl. tech + 9 regional channels), LatePost (94), 36Kr (10), Tsinghua AIIG (57)
- Legal: Supreme Court IP Tribunal (ipc.court.gov.cn, crawler built, pending first deep run)
- 227,516 cross-document citations (14,265 LLM-sourced)
- Stored in `documents.db` (SQLite, ~3.9GB). **As of June 2026 the authoritative
  copy lives on the droplet, not the Mac** — see Architecture below.
- Title translations: ~99.7% of titles have `title_en` (free Google/deep-translator
  pass). References: `references_source` on ~133k docs (`regex_v1` + `deepseek_v2`).
- Corpus counts above are an April-2026 snapshot (~135k); the live total is
  higher (**~277k as of Aug 2026**, after the citation-driven historical backfill —
  see the Research layer below). Check `/api/v1/stats` for the current number.

**Aug 2026 additions (this build-out):**
- **Provincial department tier** (119 sites, ~10.8k docs) via `govcms --group dept`:
  西藏 (xz_*, 20), 宁夏 (nx_*, 19), 福建 (fj_*, 38), 重庆 bureaus (cq_*, 40+). Plus
  province portals 辽宁/西藏/宁夏/青岛.
- **District tier** (22 sites, ~870 docs): Beijing 海淀 (bjd_haidian, on the
  `zyk.bjhd.gov.cn` content subdomain — found via browser network inspection) +
  5 more BJ districts (通州/大兴/平谷/门头沟/西城, needing 4 new URL dialects) +
  Nanjing/Wuhan/Chongqing districts (njd_/whd_/cqd_).
- **Central**: cnipa (知识产权局, /art/), dangyuan (共产党员网 12371, new ARTI dialect).
- **Web features**: `/collections/oil` (topical collection, live corpus + curated
  annotations), source-type **ontology** (`data/source_ontology.yaml` + "exclude
  news" filter on search/browse), **BM25 relevance** search (below), Canvas-rendered
  network graph (bounded + cached, ~5s→0.3s).
- **Research layer (2026-08-22 — pivot from crawl-volume to analysis).** Goal
  clarified: political-science research on China as a bureaucracy (institutional /
  comparative governance). See `memory/project_research_pivot.md`. Shipped:
  - **Policy Lens** — `/lens` (`web/services/lens.py`, `web/templates/lens.html`): a
    topic/document dossier. `?q=<topic>` → attention timeline, admin-level &
    genre & issuer breakdowns, most-cited anchor docs (title-match only, no body
    scans, 1h cache). `?doc=<id>` → outbound/inbound citation neighborhood.
  - **Policy Tracker (2026-10-01)** — `/tracker?topic=<area>&weeks=<n>`
    (`web/services/tracker.py`, `web/templates/tracker.html`): the LIVE daily/weekly
    layer (`docs/research/daily-tracker-concept.md`). Reads only two nightly
    precomputed tables, so pages render in ~0.03s: `diffusion_events` (the
    auto-matcher — each sub-national doc → the central instrument it implements,
    match_type citation/title_reissue/topic_genre + lag_days; built by
    `scripts/rnd/analysis/build_diffusion_events.py --write`, validated to
    reproduce the hand-built cascades in `consumption-diffusion.md`) and
    `tracker_weekly` (per topic × ISO week × admin_level new-doc + cascade counts,
    `scripts/build_tracker_rollup.py`). Both rebuild in `daily_sync.sh` Phase 2c
    after citations/scores/topics. Anchor set excludes `npc` 地方法规 (they're
    local 人大 regs mis-leveled as central) and explainer representatives.
    **Intensity columns (2026-10-08):** `tracker_weekly` also carries `authority_mean` (mean
    adopter authority weight: provincial 3 / municipal 2 / district 1), `text_median` (median
    adopter body chars, from `doc_len`) and `elab_median` (median adopter chars / anchor chars).
    TWO dimensions on purpose, from the IP&M-2025 replication in
    `docs/research/diffusion-intensity-index.md`: they correlate at Spearman −0.085 and the sign
    flips to +0.128 under a stricter spec, so one composite would discard real information.
    `authority_mean` is a MEAN and never a sum — summed over adopters it correlates with
    `cascade_events` itself at +0.957, i.e. a second copy of the count. Known
    gap: `diffusion_events.topic` stores only the anchor's FIRST topic tag; the
    tracker service compensates with a cached anchor→topics map. **A consequence measured
    2026-10-07:** since a cascade is labelled by its ANCHOR's `topics_algo`, and the
    mirror-determinism fix changed which copy of a text is the anchor for ~18.8k titles, every
    topic-labelled aggregate shifted by RELABELLING rather than by any denominator effect. It
    flipped which policy area is slowest in `policy-tempo.md`: Culture's cascade count FELL
    48 → 26 while its denominator rose 743 → 765, so Culture replaced Tourism as slowest. Treat
    any topic-level series as sensitive to anchor selection, and re-base it after an identity
    change instead of assuming only the counts moved.
    **A second trap in the same family, found 2026-10-08: `media` is its own `admin_level`, so
    "non-central" is NOT "sub-national".** On the generative-AI rule a central-vs-non-central cut
    gives 47 of 105 non-central (45%) and reads as local diffusion; 44 of those are `media`
    (Xinhua, People's Daily, 36Kr, Phoenix) and 39 are `genre='news'`, leaving sub-national
    **government** at 6 of 105 (5.7%) — an eightfold overstatement. Split the levels explicitly
    (`central` / `provincial|municipal|district|department` / `media`) in any diffusion measure;
    `docs/research/ai-governance-diffusion.md` finding 2 carries the worked case.
    **A third, found 2026-10-08: TIER and KIND-OF-BODY are different axes, and `admin_level_doc`
    encodes only the first.** `sites.admin_level='department'` is not a tier — all 14 such sites are
    Shenzhen municipal bureaus, and the identity layer correctly calls their documents `municipal`.
    But a real finding lives on the kind axis: holding tier constant, prefecture-city governments
    relay provincial text at **9.3%** and Shenzhen city bureaus at **0.9%** (6,705 vs 699
    same-province pairs, `docs/research/fidelity-provincial.md`). So a claim about "departments"
    versus "cities" is about the kind of body, and must be stated that way — `admin_level_doc`
    cannot express it, and `sites.admin_level` is the only place the kind survives, mislabelled as
    a level. Two memos stated such a finding in level vocabulary and both needed correcting
    (`diffusion-fidelity.md`'s four-step gradient, which was really three; this one's, which was
    right but misworded).
    **Sweep closed 2026-10-09, with its real scope.** Of seven memos flagged, **three were genuinely
    on `sites.admin_level`** and all three held or improved: `recentralization-experimentation` (the
    2013 upward-citation step is **+16.1 pt** per-document against +17.9 site-based, despite **23.7%**
    of edges having an endpoint reclassified); `attention-campaigns` (**strengthened** — the central
    campaign share goes 0.21→1.00% site-based but **0.28→1.31%** per-document, roughly twice any
    other level instead of modestly ahead, because ~28k npc regulations sat in the central
    *denominator*); `joint-issuance` (**headline immune** — its fixed gov/ndrc/mof/mee set excludes
    npc, so only the all-central variant shifts, by +6 to +7.5 pt). **Four needed nothing:**
    `diffusion-atlas` and `fidelity-jiangsu` inherit `admin_level_doc` through `diffusion_events`,
    `bottom-up-channel` queries it directly, and **`citation-network-structure` built its own
    per-document re-leveling before `doc_identity` existed** — it re-levels the 28,184 npc 地方法规
    from `publisher` and prints the uncorrected matrix beside the corrected one.
    **Method note for the next audit:** I decided which memos needed checking with a grep counting
    *mentions* of level words, and it over-reported by more than half (3 real of 7 flagged). Grep the
    SQL shape — `s.admin_level` inside a FROM/WHERE — not prose mentions of "central".
  - **Per-document identity layer (2026-10-06)** — `doc_identity` side table
    (`scripts/build_doc_identity.py`, nightly Phase 2b LAST step, `--force` because the
    nightly holds the lock; ~37s, one transaction): `admin_level_doc` + `level_source`
    (per-DOCUMENT level from issuer/文号/npc-publisher/title-cue, falling back to the
    site; 98% precision; 21% of docs differ from their site's level, incl. all 28.6k npc
    地方法规 which are provincial/municipal, not central), `instrument_id` +
    `instrument_role` (canonical|mirror|unique; mirror promulgations of one text pooled by
    normalized title-core within ±400d, edition-aware — 政府信息公开条例 is 2 instruments,
    2007 and 2019), `genre` (promulgation|implementing|explainer|readout|news|other, 88%),
    `date_quality` (good|crawl_stamped|missing; `crawl_stamped` fires only when ≥70% of a site's
    modal-crawl-day docs are dated THAT day, currently 0 docs. The earlier "76 sites / 29k
    crawl-stamped" was a false positive of a ≥70%-in-crawl-year rule that caught shallow
    archives; hand-checked 2026-10-07, see `corpus-lessons.md` A4. The rule also sums bulk
    DATE-days (≥20 docs & ≥10% of a site on one day, day-01 exempt, ≥50% total) to catch a
    source CMS's page-regeneration stamps, the Suzhou shape: 3,354 docs sat on two 页面生成时间
    dates and were redated from the article header / 发文日期 / URL month. `scripts/redate_from_html.py
    --site X [--dry-run]` re-parses saved HTML for dates without a recrawl, routing site_key →
    the crawler's own dater (`SITE_DATERS`), same pattern as `backfill_from_html.py` for bodies.
    Month-precision fallbacks land on day 01 and still read `good`; there is no precision column),
    `lead_issuer` (from `doc_issuers`), `localized_of` (the in-chain higher-level doc whose
    stem a sub-national promulgation re-issues; set on the 2,583 docs re-typed `implementing`.
    The flip requires the parent to be CENTRAL or in the doc's own province/city chain via
    `data/city_province.csv`, and the stem must not be a housekeeping genre like 议事规则 /
    三定规定 — a 60-doc hand-check (`docs/working/qa-genre-flip.md`) found the earlier
    any-higher-text rule 80% precise, every error out-of-chain or housekeeping).
    Rationale: `docs/research/corpus-lessons.md` A1-A5
    — the replications showed level/instrument/genre/date/issuer were inferred or
    per-site. `build_diffusion_events.py` now reads level, pooling and the implementing
    flag FROM this table (its own derivations were deleted). Prefer joining `doc_identity`
    over `sites.admin_level` / `algo_doc_type` in any new analysis.
  - **Identity-layer additions (2026-10-07)** — `doc_identity` gained `province` (2-letter
    code per DOCUMENT from lead_issuer / 文号 agency / publisher / masthead / `localize()`, so
    the 28.6k npc 地方法规 and other sub-national docs on national sites join provincial
    chains; `build_diffusion_events` and `pairs.py` prefer it over the site map in
    `scripts/rnd/analysis/geo.py`, which itself derives a site's province from `sites.name` ×
    `data/city_province.csv` with the hand table as override) and `instrument_kind`
    (framework | housekeeping | other, from the issuance wrapper + title core; replaces the
    matcher's `is_framework` regex gate, which a 60-doc hand-check found 23% precise,
    `docs/working/qa-framework-gate.md`). `localized_of` is now date-ordered: the trigger must
    be dated ≤ the doc + 7 d (+31 d for month-precision dates) and the NEAREST earlier in-chain
    parent wins (488 reversed edges were later central re-issuances, not re-posts); flips
    2,592 → 1,958. Resolver: `data/instrument_aliases.csv` (cited-as → held title, applied only
    when the ref has no exact candidate), HTML-entity unescape of refs, and the title index
    floor lowered 8 → 5 chars (1,661 short held titles like 广东省公路条例 were never candidates).
    Research infrastructure: `scripts/rnd/analysis/pairs.py` builds the union pair set
    (citation ∪ title_reissue ∪ localized_of) with the memos' fidelity scores in code
    (`docs/research/pair-channels.md`: the citation-only relay figures are floors, +0.2 pt).
    New memos: `fidelity-jiangsu` (nested findings replicate on Jiangsu, on one city),
    `policy-tempo` (B7: the tracker is an instrument for burstiness and level timing, not yet
    for cross-area tempo), `bottom-up-channel`, `pair-channels`.
    **(2026-11-12) `province` now STORES the site fallback**, with `province_source` = `doc` |
    `site` | NULL: a reader of the raw column (the global-discourse concept scan) had seen
    40,612 of 70,017 post-2025-07 sub-national docs as province-less, 40,531 of them on a site
    with a known province. The two in-house consumers already did `iprov or province_of(site)`,
    so their output only moves where a site label was WRONG: `suzhou_ah` is named 宿州 (Anhui)
    but crawls www.suzhou.gov.cn, 苏州 (Jiangsu) — now overridden to `js` in `_PROV_EXACT`, and
    `contradicted_sites()` withholds the fallback (loudly) on any site whose own per-document
    provinces mostly disagree with its label. Per-doc only: `WHERE province_source='doc'`.
  - **Instrument succession (2026-10-06)** — `instrument_succession(instrument_id,
    successor_id, relation, confidence, evidence, lag_days)` (`scripts/build_instrument_succession.py
    --write --force`, Phase 2b right after doc_identity, ~70s). Relations: superseded_by_stated
    (body 废止 sentences naming the predecessor, 0.95), revised_edition (same title-core minus
    edition markers, 0.85/0.70), renamed (same lead issuer, 0.65), pilot_to_national (the
    successor detector, 0.70-0.93). Strict date ordering → a DAG; one successor per predecessor
    per relation. 12,820 rows; hand-checked 75-85% strict / 85-95% lenient per relation. Why:
    `doc_identity.instrument_id` pools COPIES of one text but not EDITIONS or renamings, which
    is where the pilots-that-scale gap lived (`successor-detector.md`); with this table 11.3% of
    central pilots have a visible successor vs 5.9% by the pilot rule alone.
  - **Nightly validation (2026-10-06)** — `scripts/validate_cascades.py`, Phase 2d after
    the 2c rebuilds: 15 read-only checks (known cascades GD 52d / JS 82d / BJ 116d; 城乡规划法
    inbound band; AI+ implementing vs mentions; proxy-target guards; table sanity; top-5
    rank are formal instruments). The 城乡规划法 check is now TWO checks, `cxgh_edges`
    (`COUNT(*)` edge rows, what `citation_rank` weights) and `cxgh_citers`
    (`COUNT(DISTINCT source_id)`, self-cites dropped, = `doc_inbound.inbound`), because the
    single check printed "inbound citations" while counting edges and that ambiguity caused a
    false alarm on 2026-10-07 (someone compared yesterday's `edges` against today's `inbound`
    and read a healthy +16 as a 235-citer drop). Keep both: the gap between them IS the
    duplicate-edge overhang (251 citers carry 2+ edges), which is now monitored instead of
    invisible. The **AI+ check** was split the same way on 2026-10-07 and for the same reason:
    `aiplus_implementing` counts only the CONFIRMED tiers (`citation` + `title_reissue`, 29 on
    the current build, matching what the AI memos quote), `aiplus_topic_genre` carries a loose
    ceiling for the matcher's "probable-but-unconfirmed" tier, and the source gate compares
    mentions against the confirmed count. It had FAILED at 131 on a rebuild where the cascade
    had not changed: 102 of the 131 were `topic_genre`, which is gated on the anchor's
    `citation_rank >= TOPIC_ANCHOR_CR` and switched on when the mirror fix consolidated AI+
    edges onto the pool's canonical copy. **The general lesson, now three times over: when a
    nightly check fails, first ask whether its metric conflates two things.** Fails loudly
    (exit 1, `🧪 Validation:` Telegram line)
    but never aborts publish. `--set NAME=VALUE` overrides a threshold for testing. Run it
    after ANY resolver/matcher/identity change.
  - **Research memo reader (2026-10-01)** — `/research` (index, curated by the
    volume's structure) and `/research/<slug>` (`web/services/research.py`,
    `web/templates/research.html`, `research_doc.html`): renders `docs/research/*.md`
    via python-markdown (tables, fenced code; `name.md` cross-links rewritten to
    `/research/<name>`), 1h cache keyed by mtime, slug locked to `^[a-z0-9-]+$`
    inside `docs/research/` (traversal → 404). The research memos are committed
    and deployed; add a new memo by dropping a `.md` in `docs/research/` and
    (optionally) adding its slug to the curated order in `research.py`.
  - **Discourse tracker (2026-11-12)** — `/discourse?concept=&weeks=` reads `discourse_weekly`
    (concept × speaker type × ISO week, docs + per-speaker denominator, `concept='_all'` rows
    carry the denominator) and `discourse_concepts`, built by `scripts/build_discourse_weekly.py`
    (nightly Phase 2c, ~2 min, `--since`/`--out`/`--dry-run`). ONE source of truth for the 49
    concept regexes and the speaker classifier: `web/services/discourse_vocab.py` (the
    `scripts/rnd/analysis/global_discourse/` scripts import from it). Dedup is one copy per
    title per speaker type per week. **Guancha bodies carry page chrome**: 934 stored bodies
    are title + timestamp + a 相关推荐 / 观察者头条 headline list, and a plain match counts terms
    that appear only in that list (伪史论 28 → 8 real documents). `strip_chrome` cuts at the
    first header line and drops pages with under 30 article characters; any commentary count
    must go through it. Known loose regexes (kept because the memo reports them): bare
    话语体系, 中国方案 (technology uses), 胸怀天下 (generic praise).
  - **Disputes reader (2026-11-12)** — `data/disputes/*.json` (positions, quotes verified as
    substrings of `body_text_cn`, counts, labelled readings) rendered by
    `scripts/rnd/disputes/build_disputes.py` into one hash-routed page. Background and the
    field it speaks to: `docs/research/global-discourse-map.md`,
    `docs/research/ideology-literature-review.md`.
  - **Genre typer** — `scripts/rnd/classification/genre_typer.py` (wired into
    `compute_scores.classify_doc_type`): strips HTML/文号/date tails + adds ~11
    genres; cut `algo_doc_type='other'` from ~50% → ~37.6%.
  - **Docs**: `docs/research/research-agenda.md` (12 tiered research questions +
    operationalizations) and `docs/research/consumption-diffusion.md` (worked
    proof: the 2024–26 以旧换新/提振消费 top-down cascade — GD +20d, ~49d median lag).
  - **Citation-driven crawl queue** — `scripts/rnd/discovery/build_citation_crawl_queue.py`
    + `docs/working/citation-crawl-queue.csv`: ranks the ~219k UNRESOLVED citation
    edges into ~125k distinct missing documents by inbound demand, so the citation
    graph itself is the "what to crawl next" list.
  - **Historical backfill (2026-08-23)** — fleet-fixed 6 crawlers to reach archives
    they under-crawled; recovered **+13,165 docs** (263,805→276,970) and **+16,119
    resolved citations** (→248,115). Per-institution: Beijing 5,721 (Pager pagination
    fix, zcjd archive to 2006), Jiangsu 4,116 (`_get_total_pages` placeholder-cap fix,
    to 2003), MOF 1,880 (财政部文告 gazette walker, 2000–), Chongqing 584 (废止失效
    metadata), Shanghai 156 (沪府办规), Shenzhen 94 (gkmlpt `--search` JSONP index).
    **KEY FINDING — the coverage ceiling is real:** resolution % held ~flat
    (52.05→52.16) despite +16k resolved, because the 13k new docs brought +30k of
    their OWN citations (many dangling). The absolute resolved count, not the %, is
    the honest metric. **(Corrected 2026-10-07, `docs/working/a6-recoverable-head.md`.)**
    Of the four "delisted" head items only 苏住建规〔2011〕4号 is truly gone. 深圳市行政听证办法
    (2006) and 深财规〔2023〕3号 (采购供应商信用信息管理办法) live in the Shenzhen 政府公报
    archive `sz.gov.cn/zfgb/<year>/` — **both are now HELD (2026-10-07)**: `crawlers/sz_gazette.py`
    walks that archive through NFCMS JSON and brought in **11,450 documents spanning **31.4 continuous years, 1995-04 to 2026-09** (corrected 2026-10-07 by `sz-gazette-scoping.md`: the 59 pre-1995 rows sit in retrospective compilation issues printed 2002-03, and the platform's earliest real issue folder is `zfgb/1995/gb68`, so issues 1-67 were never published; dates themselves are sound, 文号 year matches date year on 921 of 930 rows for 1987-2001), including `4952494` 《深圳市行政听证办法》 市政府令第157号 and
    `10832248` 深财规〔2023〕3号, together ~167 citers of demand. **Of the four, only
    苏住建规〔2011〕4号 is still genuinely gone.** (byte-checked; http only, https fails from Python);
    广东省控规条例 was ALREADY HELD under its full title 广东省城市控制性详细规划管理条例 and
    is resolved by a row in `data/instrument_aliases.csv` (340 citers, zero crawl). The
    top-400 unresolved head: 29% confirmed reachable from NYC, 43% likely, 16% is the
    部门规章 wall (ministerial 令 not in gov.cn's library, ministries blocked → HK / 北大法宝),
    10% queue noise (permit names, GB standards). The queue's `coverage_status`/demand are noisy
    (false-`have`, already-resolved, delisted), so per-institution investigation
    (not blind mass-crawl) is required — Chongqing was ~98% already complete.
- **base.fetch() now gunzips** gzip/deflate responses (some gov servers force-gzip).
- **Coverage audit**: `docs/working/coverage.csv` (rebuild via
  `scripts/rnd/discovery/build_coverage_csv.py`) — ~14/34 provincial units crawled;
  the gap is mostly **datacenter-IP-BLOCKED** province portals (the droplet's NYC IP;
  need a residential fetch vantage — browser reads them but the crawler still hits
  the WAF on policy sections). Tier-1 (北上广深) all covered.
- **Source ACCESS map (what we CAN/CANNOT reach)**: `docs/working/source-access-map.md`
  — the authoritative, living reachability record (Tier A crawled / B reachable-new /
  C proxy-gated / D anti-bot / E SPA-search-gated / F dead). **Refresh** it by re-running
  `scripts/rnd/discovery/reachability_sweep.sh <list>` ON THE DROPLET (its NYC IP is the
  vantage). KEY METHOD: HTTP 200 is unreliable for CN gov sites (200 + 160-byte redirect
  stub / ~1KB anti-bot shell) — always byte-check + follow redirects. Reachable-new
  targets found 2026-09: 青海/云南/新疆 provinces + 民委 NEAC (no proxy needed).
- **SECTION coverage (2026-11-25): "we crawl the ministry" is not "we crawl its sections".**
  Measured: samr had six sections and no 新闻发布厅; gov.cn read one JSON feed (a few
  policy documents a week) and none of 要闻; mfa and nea were fully configured in
  `govcms.SITES` and **in no line of `daily_sync.sh`**, so nobody crawled them (153 and 2
  documents); Shanghai parsed every listing to 0 rows after a template change and reported
  success for ten months. Site-level counts (`site_stats`, `coverage.csv`) can see none of
  that. Three pieces now do:
  - **`section_registry`** table, built by `scripts/build_section_registry.py --write`
    (nightly Phase 2c, ~1-1.5 min). It reads every crawler's sections FROM THE CODE by
    shape (`SECTIONS` / `DEPARTMENTS` / `FEEDS` / `INDEX_URLS` / a `SITES` registry's
    `sections` ...), so a section added to a crawler shows up with no second table to
    maintain. Per section: docs, with-body, newest date, staleness (fresh <=14 d, aging
    <=45, stale), matched by the stored `classify_main_name` label first and URL path
    prefix second. A site whose crawler exposes no section structure is a row saying
    **sections unknown** (107 sites), with the URL families we hold beside it; a site in
    the DB that no crawler declares says **no crawler**. It also parses `daily_sync.sh`
    and marks each site nightly / weekly / **not scheduled**.
    `tests/test_section_registry.py` fails if a central site is unscheduled without a
    stated reason.
  - **`data/known_missing_sections.yaml`**: the sections we know a site has and do not
    crawl (status missing / broken / blocked / added, each with an example URL). Hand-kept
    on purpose: the registry can only describe what a crawler declares.
  - **`/admin/sections`** (`web/services/sections.py`, `admin_sections.html`): both side
    by side, per site, filter by level or `?issues=1`. Reads only the table and the YAML
    (40 ms for all 564 sites).
  - **Triage 2026-11-30** (`docs/working/section-triage-2026-11.md`): of 259 "no docs
    matched", 136 were matching artefacts, so the registry now gives SHARED credit
    (`docs_shared`: same label, or URL under another section), matches a stored label that
    is a path and a `/x/` section to subdomain `x.`, and says **`not attributable`** where a
    crawler stores no section label (people, finmedia, chinalawtranslate). The biggest
    stale cause was invisible as such: **every `*.cq.gov.cn` host times out from the droplet
    (since ~2026-09) and the dept group died at its 1800 s cap inside Chongqing every night,
    so 36 district sites after it were never crawled.** `govcms` now has a ZONE breaker
    (4 consecutive network failures on 2+ hosts of one zone -> skip the zone for the run).
  - **`section_discovery`** (`scripts/discover_sections.py`, weekly Sunday, Phase 2c):
    the columns each central site / provincial portal shows in its own navigation, diffed
    against declared sections, held URL families, the YAML and a chrome list; `new` rows,
    ranked by `score`, are a panel on `/admin/sections`. A candidate list, not a defect
    count (3,798 new on the first run, 699 ranked >= 3).
  Press sections specifically: `docs/working/press-conference-coverage.md` (61 central
  bodies; built by `scripts/rnd/discovery/press_section_audit.py`). Before adding a
  section, run `scripts/rnd/discovery/probe_section.py <list URL>` ON THE DROPLET: it
  uses the govcms lister and body extractor and reports rows, rows already held, and body
  lengths. **Four traps this audit hit, each of which had been read as something else:**
  (1) *a 404 on every section of a host whose homepage answers is a wrong PATH, not a
  geo-fence* — nea's paths carried a `/n/` prefix that never existed and the entry said
  "PROXY-GATED"; (2) *an empty parse is not "fully held"* — Shanghai's early exit turned a
  template change into ten months of "0 new"; (3) *a listing that works says nothing about
  the article template* — samr's 司局 columns listed 26 rows and extracted 1 body until the
  second body container was added; (4) *a feed row is not an article* — 107 of 395 gov.cn
  要闻 rows are tv.cctv.com videos and 75 of 480 新闻发布 rows are mini-site index pages.
  Also: **`body_text_cn != ''` reads the whole body** (overflow pages and all) while
  `octet_length(body_text_cn) > 0` is answered from the record header on SQLite 3.43+:
  213 s against 54 s cold for the same scan. And `url` / `classify_main_name` sit AFTER
  the body in the record, so read them from their covering indexes, never in a table scan.

## Key Commands

### Crawling
```bash
python3 -m crawlers.gkmlpt --list-sites        # Show all gkmlpt sites
python3 -m crawlers.gkmlpt --site sz            # Crawl one site
python3 -m crawlers.gkmlpt --backfill-bodies    # Backfill missing body text
python3 -m crawlers.gkmlpt --sync               # Incremental sync (detect new/changed)
python3 -m crawlers.gkmlpt --stats              # Show DB stats

python3 -m crawlers.ndrc                        # NDRC crawler
python3 -m crawlers.gov                         # State Council crawler
python3 -m crawlers.gov --feed yaowen          # one feed of gov.FEEDS: zuixin 政策文件 / yaowen 要闻 / fabu 新闻发布
python3 -m crawlers.gov --briefings zccfh --years 2017-2026 --db X.db   # 国务院政策例行吹风会 transcripts by mini-site number
python3 -m crawlers.gov --briefings gwylflkjz --db X.db                  # 2020-22 联防联控机制 pressers (nightly: the fabu feed routes its own mini-site rows)
python3 -m crawlers.mofcom --section xwfbh --max-pages 33 --db X.db     # 商务部例行新闻发布会, whole column (489, 2007-); nightly = incremental
python3 -m crawlers.ndrc --section wszb --max-pages 20 --db X.db        # 发改委 新闻发布会 (wzsl/wenzi.json); `xwfb` = 新闻发布. Nightly caps 1 / 2 pages
python3 -m crawlers.mee --section xwfb --max-pages 84 --db X.db         # 生态环境部 新闻发布 (例行发布会实录); nightly_pages 2
python3 -m crawlers.miit --section xwfbh_gxb --max-pages 5 --db X.db    # 工信部 新闻发布会 columns xwfbh_bu/gxb/cfh/qt (jpaas unit API); nightly 1 page
# Press transcripts are mini-sites, not articles; the per-crawler traps are pinned in
# tests/test_press_sections.py and listed in docs/working/press-conference-coverage.md.
python3 scripts/build_section_registry.py --dry-run --site samr   # configured sections vs held, one site
python3 scripts/build_section_registry.py --write                 # rebuild section_registry (nightly Phase 2c)
python3 scripts/discover_sections.py --dry-run --site mee          # DROPLET: nav columns no crawler declares
python3 scripts/discover_sections.py --write --budget 1500         # weekly (Sunday): upsert section_discovery
python3 -m crawlers.govcms --group dept --only bjd_haidian,njd_gulou --deep --max-pages 5 --db X.db  # backfill a group subset
python3 scripts/rnd/discovery/probe_section.py <list-url>         # DROPLET: rows / held / body lengths, writes nothing
python3 scripts/rnd/discovery/press_section_audit.py --out p.csv  # DROPLET: press sections of every central site
python3 scripts/rnd/discovery/press_section_audit.py --level provincial,municipal,district,department \
    --probe --news-volume --workers 6 --out p.csv              # DROPLET: every other site (~450, ~1-2 h); --tier 1,2 narrows
# Sub-national press sections (2026-11-30): crawlers/press.py is a REGISTRY of press columns
# (新闻发布会 / 新闻发布 / 发布稿) crawled INTO the site_key their own crawler owns (gz stays
# gkmlpt, sh stays shanghai): BORROWS_SITES = True tells build_section_registry to declare the
# column on that site without making `press` its module. Listing/body/date are govcms's, behind
# its zone breaker; per-entry dialects: `link_re` (北京 /shipin/Interviewlive/<n>.html),
# `body_re` (北京's transcript in #interviewTextList), `include` / `exclude_title` (上海's hall
# also links 发言人简介), `script_rows` (document.writeln lists). Audit + decisions:
# docs/working/press-sections-all-sites.md. Nightly: --tier 1,2; weekly (Fri): --tier 3,4,5.
python3 -m crawlers.press --list-sites
python3 -m crawlers.press --site sh --probe          # page 0 through the entry filters + bodies, writes NOTHING
python3 -m crawlers.press --tier 1,2 --deep --max-pages 15 --limit 300 --db X.db   # backfill, 300 new/entry
python3 -m crawlers.mof                         # Ministry of Finance
# 财政部文告 2024+ (2026-11-30): each issue is ONE compendium PDF, so the gazette walker stored
# nothing. The splitter (crawlers/mof_gazette.py) cuts each issue into one row per document,
# using the issue's own 目录 as the identifier: every 目录 entry must be found in order (title
# confirmed by its 文号 on the head line), on the printed page the 目录 gives, or the WHOLE
# issue is refused (logged, nothing stored, exit 1). url = <issue pdf>#doc=<n>; date = the
# document's own head date (a 令's = the minister's signature date), never the issue date;
# relation = issue=<y>-<nn>;doc=<n>;of=<count>;issue_date=;pdf_posted=;text=layer|ocr_vision.
# A doc already held on site mof (same 文号 + similar title, or same title) is skipped.
# 5 issues (2024 第7/8/11期, 2025 第10/11期) have NO text layer (glyphs drawn as outlines):
# OCR them on the Mac with Apple Vision first, then pass --text-dir to the droplet run.
python3 -m crawlers.mof --gazette-split --years 2024-2026 --db X.db --pdf-dir P --text-dir OCR --ref-db documents.db
python3 -m crawlers.mof --gazette-split --years 2026 --dry-run      # split + report, write nothing
swiftc -O -o /tmp/vision_ocr scripts/rnd/ocr/vision_ocr.swift        # MAC: then
python3 scripts/rnd/ocr/ocr_pdf_vision.py --bin /tmp/vision_ocr --out OCR 2024-07.pdf ...   # writes OCR/<key>.ocr.txt
python3 -m crawlers.mee                         # Ministry of Ecology & Environment

python3 -m crawlers.beijing                     # Beijing (5 sections)
python3 -m crawlers.shanghai                    # Shanghai (6 sections, year archives)
python3 -m crawlers.jiangsu                     # Jiangsu (jpage API)
python3 -m crawlers.zhejiang                    # Zhejiang (dept subdomains, IPv6)
python3 -m crawlers.zhejiang --dept fzggw       # One department only
python3 -m crawlers.chongqing                   # Chongqing (3 sections, 697 docs)
python3 -m crawlers.wuhan                       # Wuhan (5 sections + AI portal)
python3 -m crawlers.nda                         # National Data Administration (5 sections, 379 docs)
python3 -m crawlers.sic                         # State Information Center (1,117 docs)
python3 -m crawlers.ipc_court                   # Supreme Court IP Tribunal (~75 recent, --deep for full 5k)
python3 -m crawlers.spp                          # Supreme People's Procuratorate 最高检 (法律法规库, ~40 docs)
python3 -m crawlers.csrc                         # Securities regulator 证监会 (政策法规库, ~150 docs) + its column SECTIONS at 2 pages
python3 -m crawlers.csrc --section jczf --max-pages 19 --db X.db   # 稽查执法 whole column (~340); `xwfbh` = 新闻发布会 (closed 2024)
python3 -m crawlers.chinatax                     # Tax admin 税务总局 政策法规库 (~9,900 docs; C3VK cookie + JSON API) + NEWS_CHANNELS at 2 pages
python3 -m crawlers.chinatax --max-docs 500      # Bounded backfill chunk
python3 -m crawlers.chinatax --news sabg --max-pages 58 --db X.db  # 税案通报 whole column (~1,160); `xwfbh` = 新闻发布会 (4 pages)
python3 -m crawlers.npc_flcaw                    # 全国人大 法律草案征求意见 (JSON API): open drafts + newest closed page, nightly
python3 -m crawlers.npc_flcaw --all --db X.db    # every closed draft (~400, 2008-): 草案说明 as body, comment counts in relation
# Section-discovery top 20 (2026-11-30, docs/working/section-triage-2026-11.md): samr `xzcfjd`
# 行政处罚决定, govcms sections for mwr/mara/mct/mem/moj/ncha/safe/sasac/mfa/npc_dbgz.
# Two govcms parser changes came with it: `_list_articles` retries a ZERO-row page
# entity-unescaped with single-quoted hrefs normalized (ncha's Hanweb recordset), and the
# body containers gained mct `gsj_htmlcon_bot` and mwr `gknb_content` (UPPERCASE <P>).
# Pinned in tests/test_discovered_sections.py.
python3 -m crawlers.ccdi --probe                 # 中央纪委国家监委 CCDI: PROBE ONLY. BLOCKED 2026-11-25 from droplet AND Mac: every path (robots.txt too) is HTTP 200 + ~750-byte Wangsu seccaptcha.haplat.net slider page, infoString decodes to typ=blacklist. Not bypassed on purpose; needs a non-blacklisted vantage. Its 审查调查 notices arrive meanwhile via dangyuan (12371) / Xinhua reposts.
python3 -m crawlers.pbc                          # People's Bank of China 央行 条法司 (规范性文件+部门规章; 541 docs, 1993–)
python3 -m crawlers.pbc --probe                  # enumerate the section lists, write NOTHING (reachability check)
python3 -m crawlers.pbc --max-pages 3            # bound the walk (default 40; the 条法司 sections are <= 22 pages)
# 3 sections, each (path, label, per-section cap): 规范性文件 and 部门规章 walk WHOLE
# (no cap); 沟通交流 is 411 pages and is capped at 40, because instruments and policy
# signals live in that "news" section, not only in 条法司 — the 2026-10-08
# 《中国人民银行关于人民币汇率的政策立场》 (docs/research/pbc-fx-position-2026.md), the
# Monetary Policy Committee quarterly readouts, joint-ministry 通知 and the monthly
# statistical releases are all there. A DENYLIST (`_SKIP_TITLE_RE`: 会见|会晤|拜会|
# 座谈会|调研|考察) drops routine diplomacy — 81% of titles kept over 4 sampled pages,
# and every dropped one is a 会见 with a named individual. Denylist not allowlist on
# purpose: an allowlist silently drops the next document type nobody anticipated,
# which is how that position statement would have been missed.
# Historical backfill of the section is a deliberate `--max-pages 411` run (~8,200
# docs, ~2.75h of body fetches), NOT something the nightly should do under its cap.
# (FIXED 2026-10-09 — until then this documented command DID NOT WORK. The code read
# `min(max_pages, cap)`, so the 40-page cap always won and `--max-pages 411` silently
# did the ordinary walk: a real run listed 494 沟通交流 docs where 411 pages is ~8,200.
# Accepted, ran, exited 0, did something else — the sibling of a `--hops` value that
# matches no hop and also exits 0. Now an EXPLICIT `--max-pages` overrides the cap,
# because the cap guards the nightly and not the operator; `section_pages()` encodes
# that and `tests/test_pbc_section_cap.py` pins both directions.)
python3 -m crawlers.trs --site nhsa             # TRS WCM central bodies (医保局 NHSA, 广电 NRTA)
python3 -m crawlers.trs --list-sites            # Generic TRS "recordset" crawler (encrypted-param dialect)
python3 -m crawlers.govcms --list-sites         # Generic gov "t-date list" crawler (central ministries)
python3 -m crawlers.govcms --site mwr           # 水利部 (also: provinces liaoning/xizang/ningxia/qingdao t-date, cnipa 知识产权局 /art/, dangyuan 共产党员网 ARTI dialect)
python3 -m crawlers.govcms --group dept       # Crawl all department-tier + district sites (group=dept, ~140 sites) in one pass
# Dialects (crawlers/govcms.py): (A) t-date /tYYYYMMDD_ID (B) /art/ (C) content_N/c_N
#   (D) NEA hex/c.html (E) web-idx (辽宁) (F) ARTI (12371) (G) numid (H) tsid (I) hexmon
#   (J) pnidpv — G-J added for Beijing districts (通州/大兴/平谷/门头沟/西城).
# Dept families (group=dept): xz_/nx_/fj_/cq_ = 117 dept sites; bjd_/njd_/whd_/cqd_ = 22 districts.
# NOTE base.fetch() gunzips gzip/deflate responses (CNIPA & others force-gzip).
python3 -m crawlers.govcms --site mwr --discover # Map a site's t-date sub-sections (config aid)
python3 -m crawlers.tsinghua_aiig               # Tsinghua AI Governance Institute

python3 -m crawlers.moe                         # Ministry of Education (7 sections, WAS search system)
python3 -m crawlers.moe --section a16            # S&T Dept only (AI+Education, ~344 docs)
python3 -m crawlers.npc                          # National Laws Database (29k laws, metadata only)

python3 -m crawlers.sz_invest                   # Shenzhen non-gkmlpt (investment news, DRC, Longgang AI)
python3 -m crawlers.sz_invest --section fgw_xwdt  # DRC news only
python3 -m crawlers.sz_invest --section lg_ai     # Longgang AI/robotics only

python3 -m crawlers.stdaily                     # Science & Technology Daily (MOST newspaper, sitemap-based)
python3 -m crawlers.stdaily --deep              # Sitemap + homepage discovery
python3 -m crawlers.guancha                     # Guancha / Observer Network (homepage only, ~185 articles)
python3 -m crawlers.guancha --deep              # + section pages + all columnists (~400 articles)

python3 -m crawlers.elsewhere                    # elsewhere.news 别处 (VC/AI-tech news; Next.js+Supabase, HTML-scraped)
python3 -m crawlers.chinalawtranslate           # English translations of Chinese laws (~1,100 posts via WP API)
python3 -m crawlers.chinalawtranslate --category internet  # One category only
python3 scripts/match_clt_translations.py       # Link CLT posts to native docs by source URL

# Financial / business / tech press (2026-11-05). ONE module, a site registry —
# the corpus had 15 media sites and NO financial press, which is why a query for
# the 中国高科 corporate-governance case returned zero: a SOURCE gap, not a query
# bug. What the tier buys was TESTED and the first framing was too strong:
# government portals carry ADMINISTRATIVE enforcement MORE than the press does
# (整改 8.0% vs 1.4%, 行政处罚 3.9% vs 1.1%, 约谈 1.4% vs 0.1%) — obvious in
# hindsight, since a 行政处罚决定书 IS a government document. What they do not
# publish is investor-side and private-law conflict: the press runs 5.65x on
# 索赔, 3.24x on 立案调查, 1.55x on 起诉. Underpowered at n=793 (1% is ~8 rows),
# and 行政立案/刑事立案 are ~0 on BOTH sides, so the corpus cannot yet speak to
# the case that prompted this. Full table: docs/working/finmedia-sources.md.
python3 -m crawlers.finmedia --list-sites
python3 -m crawlers.finmedia --site jiemian --probe   # measure extraction, write NOTHING
python3 -m crawlers.finmedia --tier 1                 # ce, jjckb, yicai
python3 -m crawlers.finmedia --site ce --max-docs 400
# Tiers are by MEASURED reachability from the droplet, reasons in the module
# docstring and docs/working/finmedia-sources.md:
#   tier 1  ce (中国经济网/经济日报), jjckb (经济参考报/新华社), yicai (第一财经)
#   tier 2  jiemian (界面), eeo (经济观察报), tmtpost (钛媒体), huxiu (虎嗅)
#   tier 3  caixin — reachable but HARD PAYWALLED. Its article <p> content is 8
#           paragraphs / 484-658 CJK, i.e. the lede teaser, so rows carry
#           relation='body=paywall_teaser' rather than passing a teaser off as a
#           body. NOT configured: thepaper 403 (WAF), cls needs a request
#           signature (errno 10012 签名错误), stcn is a TCP blackhole, and caict is
#           412 — which MATTERS, because CAICT publishes 《智能体发展自律公约》, so
#           that document can only arrive via media coverage (still 0 titles).
# 界面 server-renders NO date on its current template (neither host; mobile and
# desktop bodies are byte-identical in CJK count), so its rows store an EMPTY
# date_published, which date_quality flags `missing`. Deliberately NOT inferred
# from the crawl day — that is the crawl_stamped failure documented above.

# Overseas CLAIMS-ONLY sources (2026-11-25): finmedia tier 7, registry in
# crawlers/claims_outlets.py. rfa (自由亚洲 政治 + RSS), voa (美国之音 中国), bbc (BBC中文 中国),
# dw (德国之声 RSS), secretchina (看中国 中南海/大陆时政/官场/官吏/内幕), epochtimes (大纪元 大陆政治),
# ntdtv (新唐人 大陆), zaobao (联合早报 中国), theinitium (端传媒 政治, PAYWALLED teaser).
# Elite-politics channels taken whole; general China surfaces through ELITE_TITLE_RE.
# Caps <= 30/site/night. Rejected: boxun (Cloudflare JS challenge, 403), dwnews (301s to
# hk01.com), mingjing (shell over a Discourse forum). Reasons in the registry docstring.
python3 -m crawlers.finmedia --tier 7 --probe       # measure, write nothing
python3 -m crawlers.finmedia --tier 7 --nightly     # what daily_sync runs
# THESE ARE CLAIM SOURCES WITH UNEVEN RELIABILITY (public broadcasters through outlets
# affiliated with a movement in open conflict with the CCP whose elite stories often rest
# on unnamed insiders). Research use must treat their content as CLAIMS ATTRIBUTED TO THE
# OUTLET ("大纪元 reported that ..."), never as an announcement or a government act. They
# are kept out of every government-document count by structure, not convention:
# sites.admin_level='foreign_media'; ontology leaf media_foreign_claims (claims_only: true,
# web.services.ontology.claims_only_sites(); under `media`, so "exclude news" drops them);
# relation 'claims=outlet_attributed' on every row; build_doc_identity treats
# foreign_media as a NON-ISSUER site level (before 2026-11-25 it did not, so a title naming
# 中共中央纪律检查委员会 would have been levelled `central`), genre always `news`, rank below
# every level so it never becomes an instrument's canonical copy; web source_type
# 'government' excludes foreign_media (it used to count it); discourse speaker() is None.
# All pinned in tests/test_claims_sources.py. Extracted claims go in data/claims/ (schema
# in data/claims/README.md). First batch 2026-11-29: data/claims/chen-jining-2026.json (61 claims,
# 17 pre-registered forecasts), verified by scripts/rnd/claims/verify_claims.py --ssh root@104.236.88.45
# (exact-substring quotes, outlet == site_key, closed enums; exits 1 and writes nothing on a
# failure; tests/test_claims_verifier.py). Memo: docs/research/chen-jining-fall-claims.md. Finding
# to keep: 43 of 61 claims are 大纪元's and one pseudonymous source (梁文江) supplies 20, so the
# tier is one insider channel plus overseas analysts; 联合早报 held 0 陈吉宁 articles.

# Structural outlets (2026-11-25): 13 outlets the research briefs cited and the corpus
# missed, as recurring CHANNEL crawls. Same module; the registry is DATA in
# crawlers/finmedia_outlets.py (its docstring has the measured volume per outlet and the
# list surfaces that were probed and rejected). All byte-checked from the droplet; none
# is blocked.
#   tier 4  cnr 央广网 (财经原创/独家/科技, index_N pagination) · cctv 央视网 (law/tech/economy
#           JSONP whole, `china` title-filtered, + local.cctv.com) · gmw 光明网 legal/tech/
#           economy channels (NOT gmrb_theory) · bjd 北京日报 · cqn 中国质量报 (总局动态/政策
#           法规/标准/反垄断/知识产权) · jschina 中国江苏网 江苏要闻 · chinanews 中新网 /cj/ + /gn/
#   tier 5  sina 新浪财经 roll API and ithome IT之家 per-day list, BOTH title-filtered by
#           POLICY_TITLE_RE (17% and 5.6% kept) · nbd 每日经济新闻 要闻 + 重磅原创
#   tier 6  rthk 香港電台 大中華+財經 (admin_level 'foreign_media') · tc609 全国数据标准化
#           技术委员会 (admin_level 'central', as tc260; on-site pages only, most of its items
#           link out to WeChat) · szhgh 红歌会网 opinion/自媒体号
# Also widened: yicai (paginated getlatest stream, ~500/day, tickers dropped by DENYLIST),
# tmtpost (快讯 via api.tmtpost.com/v1/word/list, which returns `"data": {}` without an
# `app-version: web1.0` header), xinhua (below). Expect ~675 new documents a night from
# tiers 4-6 and ~350 + ~200 from yicai and tmtpost.
python3 -m crawlers.finmedia --tier 4 --nightly          # each site at its own nightly_cap
python3 -m crawlers.finmedia --site cctv --probe --url <article-url>   # one page, write NOTHING
python3 -m crawlers.finmedia --site sina --pages 400 --db documents_outlets.db   # backfill depth
python3 -m crawlers.finmedia --site ithome --no-filter --probe         # measure the allowlist
# Four things found building it, each pinned in tests/test_finmedia_outlets.py:
#  * A <p>-density body has no notion of WHERE a paragraph sits. yicai bodies ended with
#    five OTHER articles' summaries, tmtpost's with the 快讯 ticker, chinanews' with the photo
#    rail, sina's with its site map. `body_cut` (start/end markers on the RAW html) fixes
#    new rows. REPAIRED 2026-11-30 by scripts/rnd/backfill/repair_finmedia_bodies.py
#    (functional selection: a stored line not printed inside the cut container is foreign;
#    audit finmedia_body_repairs, --revert): yicai 1,304 of 1,357 detected (not ~2,400),
#    tmtpost 397, chinanews 4; sina 0 (crawled after the cut). docs/working/finmedia-body-repair.md.
#  * body_cut ITSELF dropped chinanews' closing paragraph on 171 of 474 pages: its end marker
#    left the last <p> unclosed. cut_html now appends </p>; 242 rows restored.
#  * NOT fixed: finmedia._lines (the long-line fallback) has doubled backslashes in raw
#    strings, so `[ \\t]` turns every letter t into a space ("Unsloth Desktop" -> "Unslo h Desk op").
#  * tc609's <meta name="PubDate"> is the CMS regeneration time (an article of 2026-01-07
#    carries 2026-07-09). Only the page's own 发布时间 is read; a page without one stores ''.
#    ingest_urls now parses a registry site by that site's rules and never falls through to
#    the generic META_DATE guess.
#  * cctv's 2026 template ships the body as a JS string (`var contentdate = '…'`) into an
#    empty container: stripping <script> left 0 characters on the cited 网信办备案 article.
#  * bjd's two hosts are NOT mirrors: an xinwen id on rss2 (and the reverse) answers HTTP
#    200 with a ~110-byte stub. Never rewrite the host; "probe body not status" again.
# Xinhua channels (2026-11-25, the 2026-11-05 Open Question): /politics/, /finance/,
# /info/ and /legal/ are now paginated ds_<id>.json datasources (~1,000 items each, i.e.
# months of archive), `general` runs FIRST because it alone has no archive, and a run is
# capped at 200 new per section unless --max-new says otherwise.
python3 -m crawlers.xinhua --section politics --max-new 0 --db documents_xinhua.db   # backfill

# Party-theory journals and CASS (2026-11-12). One module, a site registry like finmedia.
# Backfill 2026-11-12: 31,673 docs (qiushi 3,255 issue-by-issue 2019-, hongqi 2,133,
# studytimes 4,766, gmrb_theory 11,080, rmlt 6,422, cssn 4,017). admin_level 'media' for
# the party venues (publications, never "central" in a diffusion cut), 'research' for cssn.
# qiushi is dated by ISSUE cover date (odd issue N = 1st, even = 16th of month (N+1)//2);
# issue/page/author in `relation`. 文化纵横 (21bcr.com) times out from the droplet; the
# 学习时报 e-paper (paper.cntheory.com) returns 418, so the studytimes.cn web edition is used.
# Parallel backfills must write ONE DB per run: next_id is MAX(id)+1.
python3 -m crawlers.theory --list-sites
python3 -m crawlers.theory --site qiushi --probe            # parse a few, write nothing
python3 -m crawlers.theory --recent --max-docs 200          # what the nightly runs
python3 -m crawlers.theory --site gmrb_theory --since 2024-01-01 --db documents_theory_x.db
# 爱思想 aisixiang (2026-11-14): walked by sequential ARTICLE ID (/data/<id>.html; 185,621 newest
# on 2026-11-14, ~55/day), so an id range is a complete denominator. A missing id is a SOFT 404
# (HTTP 200, 4.9 KB 提示信息 page, no <h3>), counted as `gone`, not `failed`. Dated by the page's
# 更新时间 = the REPOST date; the original venue is in relation as origin= (摘自/转自 line or a
# 《 人民日报 》（date 版） masthead line; empty on many rows). admin_level 'research', speaker
# `research`: a SITE label over mixed authors, including officials' 人民日报 pieces (庄荣文, 178000).
# QUOTA: HTTP 429 after ~40 requests whether spaced 0.5 s or 2 s, clear ~1 min later (measured
# 2026-11-14). So the site config carries delay=3.0 and cooldown_429=90 (fetch_paced waits and
# retries the same id), it is tier 3 (never in the default all-sites run), and the nightly runs it
# on its own line. A full backfill is ~1,200 ids/hour at best: plan in days, not hours.
python3 -m crawlers.theory --site aisixiang --min-id 150000 --db documents_theory_asx.db

# Ingest the URLs a research brief cites, one row each. The lever: the next brief
# is one command, not another hunt. Provenance lands in
# relation='ingest=url_list;tag=<tag>'. First run: 62 URLs from the 21 Oct - 4 Nov
# briefs → 50 stored / 7 held / 5 blocked.
python3 scripts/ingest_urls.py --urls-file brief_urls.txt --dry-run
python3 scripts/ingest_urls.py --urls-file brief_urls.txt --tag brief-2026-11-04
python3 scripts/ingest_urls.py --list-hosts
# --date YYYY-MM-DD overrides the URL/meta date for every URL in the run. Built
# 2026-11-06 for 《电信设备进网管理办法》: gov.cn reprints 信息产业部令第11号 (2001-05-10,
# amended 工信部令第28号 2014-09-23) at /zhengce/2022-08/23/, so the URL date is the
# REPOST and storing it would misplace a 2001 regulation in 2022 — in every time
# series, in instrument_succession's strict date ordering, and in localized_of's
# ±7d parent window. A flag and NOT a smarter dater on purpose: inferring the date
# from the first 年月日 in the body is the crawl_stamped / CDN-path-as-date failure
# shape again. Validated against YYYY-MM-DD so a typo refuses loudly.
python3 scripts/ingest_urls.py --urls-file f.txt --tag legal-basis --date 2001-05-10
# Parallel Chinese-English reader for ONE document and the instruments it cites
# (scripts/rnd/dossier/, built 2026-11-06 for 工信厅信管〔2026〕42号). Three columns:
# Chinese, English, and a panel holding each cited authority's full text plus an
# annotation; both toggle between parallel columns and alternating lines.
# One folder per reader, data/dossier/<set>/ (meta.json + annotations.json + en/);
# the scripts and page are shared. Sets: agent-terminals, ai-governance-plan.
python3 scripts/rnd/dossier/dump_texts.py --meta data/dossier/<set>/meta.json --out /tmp/<set>_cn.json   # DROPLET
python3 scripts/rnd/dossier/measure_auth.py --meta data/dossier/<set>/meta.json --out /tmp/<set>_facts.json # DROPLET
python3 scripts/rnd/dossier/build_dossier.py --set <set> --cn <cn.json> [--facts <facts.json>] --out-dir <dir>
# English is keyed by ARTICLE NUMBER (第十二条), never by list index, so a later pass
# cannot shift what is done; paragraph documents use {"blocks": [...]} and the build
# refuses a block-count mismatch. Untranslated blocks render Chinese-only and count
# against the coverage badge. A new reader is a new folder, not a code edit.
# See scripts/rnd/dossier/README.md for the three defects building it exposed.
# Dreaming: distil our Claude Code session transcripts into the memory store
# (~/.claude/projects/<slug>/memory/). A local adaptation of the Managed Agents
# dreaming cookbook, whose API export cannot read Claude Code sessions. Run from
# the Mac, where the transcripts live. Nothing writes to memory/ until --apply-plan.
python3 scripts/rnd/dream/export_transcripts.py --out /tmp/dream/transcripts  # redacts; audit exits 1 on a leak
python3 scripts/rnd/dream/verify_memory.py --out /tmp/dream/staleness.md     # ok / stale / unchecked
python3 scripts/rnd/dream/dream.py --work /tmp/dream --staleness /tmp/dream/staleness.md --analyze-only
python3 scripts/rnd/dream/organize.py --work /tmp/dream                       # plans into a COPY
#   review /tmp/dream/plan.diff and /tmp/dream/decisions.md, then:
python3 scripts/rnd/dream/dream.py --work /tmp/dream --apply-plan             # backs up first, never deletes
# First run 2026-11-08: 233 transcripts, $7.14 analyze + $2.84 stage-1 organize;
# 506 proposals -> 34 new memories, 226 merges, 27 drops (mostly "CLAUDE.md already
# records it"); store 18 -> 59 files. Incremental by default (state.json), so later
# runs read only new transcripts. Secrets are redacted by a denylist of literal
# values PARSED from .env and the settings files, not by shape patterns: the
# first run leaked the Railway password, which appeared as a bare `git log -S`
# argument with no label. Pre-dream store: ~/.claude/projects/<slug>/memory_backup_20261108_predream.
# AUTOMATIC since 2026-11-08: a SessionEnd hook (.claude/settings.json ->
# scripts/rnd/dream/session_end.sh) runs export + audit + analyze, DETACHED, capped at
# --limit 20, into the persistent work dir ~/.claude/projects/<slug>/dream/ (log:
# session_end.log there). It writes PROPOSALS only; organize + --apply-plan stay manual,
# pointed at that same --work dir. DREAM_CHILD stops the analyzers' own `claude -p`
# sessions from re-triggering it. Transcripts over 400 KB (long sessions) are skipped.
# Host resolution is an EXPLICIT netloc->site_key table. A fuzzy `root in base_url`
# lookup resolved www.gov.cn to szpsq/sz/stic, because "gov.cn" is a substring of
# "szpsq.sz.gov.cn" — the hand-maintained-table bug shape again. An unmapped host
# is a LOUD refusal naming it; --allow-new is the explicit opt-in.
# Foreign sources store admin_level='foreign_media' and sit in the ontology leaf
# media_foreign: jurisdiction and publication type on SEPARATE axes, so folding
# them into `media` cannot repeat the eightfold overstatement that cut caused.
# NOTE www.news.cn contributed 0 of 6 held against 6,080 corpus documents from
# that host — crawlers/xinhua.py is missing a path family (Open Question below).
```

### English Translations
- CLT posts are stored under `site_key=chinalawtranslate`. Each post's `relation`
  field holds `cn_source=<original CN URL>;lang_ratio=<0-1>` so the matcher can
  link them to native CAC/SC/MIIT docs. About 67/466 source URLs match a native
  doc; URL normalization strips http/https since CLT mostly uses http while
  native crawlers use https.
- WP API quirk: CloudFlare 502s on `per_page=100` requests that include the
  `content` field. Drop to per_page=20 and use browser-shaped headers.

### Classification (DeepSeek API)
```bash
export DEEPSEEK_API_KEY="sk-..."
python3 scripts/classify_documents.py --dry-run --limit 5   # Test
python3 scripts/classify_documents.py --concurrency 2       # Full run (~$0.50/1k docs)
```

### Algorithmic Scoring (no LLM needed)
```bash
python3 scripts/compute_scores.py               # Compute citation_rank, algo_doc_type, ai_relevance for all docs
python3 scripts/compute_scores.py --dry-run     # Preview without saving
python3 scripts/compute_scores.py --stats       # Show score distributions
```

### Body Text Backfill (from saved HTML)
```bash
python3 scripts/backfill_from_html.py            # Re-extract body text from saved raw HTML
python3 scripts/backfill_from_html.py --site most  # One site only
python3 scripts/backfill_from_html.py --dry-run  # Preview
```

### PDF Attachment Extraction
```bash
python3 scripts/extract_pdf_text.py              # Extract text from PDF attachments
python3 scripts/extract_pdf_text.py --site gd    # One site only
python3 scripts/extract_pdf_text.py --dry-run    # Preview
```

### Separate DB Workflow (avoid lock contention)
```bash
python3 -m crawlers.beijing --db documents_new.db   # Write to separate DB
python3 scripts/merge_db.py documents_new.db         # Merge into documents.db
```

### Web App (local)
```bash
uvicorn web.app:app --reload --port 8001  # Local dev (SQLite, read-only)
# The app is SQLite-only (Postgres/Railway support removed June 2026). It opens
# documents.db read-only (?mode=ro) — safe to run alongside crawlers (WAL mode).
# UI redesigned July 2026 to an "Archive/Record" aesthetic — the design system
# lives in web/templates/base.html (IBM Plex + Noto Serif SC, paper/teal/oxblood,
# ruled catalog tables). The former Inbox/Changes/Coverage pages are consolidated
# into /admin (old routes still work, off the primary nav). In production uvicorn
# serves on port 8001 behind nginx.
# Override the DB path with SQLITE_PATH if needed.
```

**Search = FTS5 trigram index** (`doc_search`, built by `scripts/build_search_index.py`).
Search was a `LIKE '%q%'` full scan over ~240k rows run twice (rows+COUNT), ~6.5s each;
now an indexed substring lookup (~0.1s warm). Trigram tokenizer handles Chinese (no
word boundaries). Three triggers keep it synced as crawlers write — new docs are
searchable immediately, no nightly rebuild. `search_documents()` uses `MATCH` for
queries ≥3 chars (trigram min), else falls back to LIKE. **The index lives inside
documents.db; if the DB is ever rebuilt/restored, re-run `python3 scripts/build_search_index.py`
once (~22 min, one-time).** Cold first-access to a common term after a rebuild can be
slow on the 2GB-RAM droplet (page cache) — it warms quickly.

**Relevance ranking = word-segmented BM25** (`doc_search_seg`, built by
`scripts/build_search_index_seg.py`; requires `jieba`). The trigram index matches
Chinese substrings but `bm25()` over trigrams is noise, so search used to fall back
to date order. `doc_search_seg` is a second FTS5 index over jieba-**segmented** words
(contentless, `unicode61`), letting `search_documents()` rank by real `bm25()` with a
title boost + recency tiebreak. Path chain: segmented-BM25 → trigram substring → LIKE
(each falls through on 0 hits, so recall never regresses; if `doc_search_seg` is absent
the code behaves exactly as the old trigram path). One-time build ~1h, incremental
re-runs are cheap (only new ids — ~8s for a day's docs). **Wired into `daily_sync.sh`
Phase 2c** (after all writers, before the Phase 3 WAL checkpoint) so BM25 stays fresh
and the WAL never bloats (segmentation is Python, so it can't be a SQL trigger like
`doc_search`; the builder itself ends with `wal_checkpoint(TRUNCATE)` on success — a
KILLED build skips that and leaves a big WAL, so a manual run must be allowed to finish
or be followed by a checkpoint). See `docs/research/search-primer.md` + `search-proposal.md`.

**Page cache = per PUBLISH, shared across workers (2026-11-25, `web/services/pubcache.py`).**
The heavy pages were fast only on a second hit (/dashboard 13s, /chain 8s, /lens 9s,
/collections/oil 5.6s cold) because each cache was a per-process dict with a 1h TTL: both
workers paid every cold build, hourly and after every restart. Now sites/stats/categories,
dashboard, chain, tracker, discourse, collections, lens topics and the network API cache to
pickle files under `.web_cache/<generation>/`, where the generation is the mtime of
`.publish_stamp` (repo root, gitignored; falls back to the DB file's mtime). Phase 3 runs
`touch .publish_stamp` before the restart and then `scripts/warm_web_cache.py` (~3 min, one
request per URL warms both workers). **To invalidate by hand: `touch .publish_stamp`.**
Entries also expire after 26h, and tracker/discourse keys carry today's date (their windows
come from `date.today()`). Search is the exception: it stays live, so its key carries
`MAX(documents.id)` and only repeats are cached. `/lens` reads its rows in ONE query instead
of six LIKE scans, from the covering index `idx_documents_lens` (built by
`build_site_stats.py`, ~0.5s cold for any term, where a 2-char term scanning `documents`
cold took 38-64s); `/chain` caps each table at 100 rows (`?full=1` for all). The dashboard's
top-cited panel was also WRONG, not just slow: joining citations to documents by 文号 before
grouping multiplied each count by the copies sharing the 文号 (80 citations read 5,360).

**First-run search (2026-11-25, `_search_seg_title_first`).** The BM25 query's cost was the
JOIN to `documents` for the `title LIKE` boost on EVERY match (a random read each: cold
人工智能 3.6s, 经济 14s), not bm25. Now the title flag comes from an index (trigram title
column for 3+ chars, the `idx_documents_lens` scan for 2 chars), scores come from the FTS index
alone, and only the page's rows are read; when the page lies inside the title matches only
those are scored. Exact: same ids, order, snippets and totals as the old query on 10 live terms
incl. 约谈 and 跨境人民币. Measured: 3+ char terms 0.02-0.3s, 2-char ~0.33s, the ~15 2-char
terms with 100k+ matches ~1s (pre-warmed by `warm_web_cache.py`; the search key carries
MAX(id), so they stay warm only until the next stored document). **Trap found doing it:** a
`rowid IN (SELECT value FROM json_each(?))` in the WHERE clause of an FTS5 query is offered to
FTS5 as a rowid constraint and degenerates (minutes for 发展); put it in the SELECT list.
`build_site_stats.py` also creates `(classify_main_name, date_written)` and
`(algo_doc_type, date_written)` indexes for /browse and a covering index on
`document_changes` for /admin.

### Daily Crawl + Sync (runs ON the droplet via cron)
```bash
# Automated: droplet cron runs daily_sync.sh at 06:00 UTC.
#   crontab on droplet:
#     PATH=/root/china-governance/.venv/bin:/usr/local/bin:/usr/bin:/bin
#     0 6 * * * cd /root/china-governance && ./scripts/daily_sync.sh >> logs/cron.log 2>&1

# What daily_sync.sh does (on the droplet):
# 0. git pull (auto-updates code on non-Mac hosts)
# 1. Crawls all sites (gkmlpt, central ministries, provinces, media)
# 2. Backfills body text + computes algorithmic scores
# 3. Classifies unclassified docs via DeepSeek (Phase 2)
# 4. Phase 3: WAL checkpoint + restart web app IN PLACE (no rsync — it's the
#    source of truth). Detected via .is_production_droplet marker.
# 5. Sends Telegram report

# Run/inspect manually on the droplet:
ssh root@104.236.88.45 'cd /root/china-governance && \
  PATH=/root/china-governance/.venv/bin:$PATH nohup ./scripts/daily_sync.sh \
  > logs/manual_$(date +%Y%m%d_%H%M).log 2>&1 &'
ssh root@104.236.88.45 'tail -f /root/china-governance/logs/daily-*.log'

# Lock: /tmp/china-governance-daily-sync.lock.d (mkdir-based). If a run is
# killed -9, the lock dir can go stale — rmdir it manually before re-running.
```

### Deploy to Production
```bash
# Production = the droplet (104.236.88.45, NYC3, 2 vCPU / 4GB).
# The droplet IS the source of truth, so "deploy" is mostly just code + restart.

# Deploy CODE changes (the normal case):
ssh root@104.236.88.45 'cd /root/china-governance && git pull && systemctl restart chinagovernance'
# (daily_sync.sh also git-pulls automatically at the start of each run.)

# Push DATA up from the Mac (RARE — only if you crawled/built locally, e.g.
# a fresh officials.db). This OVERWRITES the droplet's live file, so be sure
# the Mac copy is actually newer:
sqlite3 documents.db "PRAGMA wal_checkpoint(TRUNCATE);"  # Flush WAL first!
rsync -az documents.db root@104.236.88.45:/root/china-governance/documents.db
ssh root@104.236.88.45 'systemctl restart chinagovernance'
# NOTE: macOS ships rsync 2.6.9 — do NOT use --info=progress2 (unsupported,
# silently prints usage and transfers nothing). Use --progress or --stats.

# Verify production:
curl -s "https://www.chinagovernance.com/api/v1/stats" | python3 -m json.tool
```

## Scripts Layout (reorganized July 2026)

- **`scripts/*.py` / `*.sh` (flat)** = ACTIVE — wired into `daily_sync.sh` or a
  documented command here (`daily_sync.sh`, `backfill_from_html.py`,
  `compute_scores.py`, `classify_documents.py`, `extract_pdf_text.py`,
  `merge_db.py`, `match_clt_translations.py`, + officials.db builders
  `compute_overlaps.py` / `fix_baike_collisions.py`).
- **`scripts/rnd/<theme>/`** = R&D / one-off tools, NOT in the pipeline (citations,
  references, translation, subsidies, discovery, backfill, eval, crawl-runners).
  These resolve the repo root via `Path(__file__).parents[3]`.
- **`scripts/README.md`** is the index (ACTIVE vs R&D + what each does).
- `analyze.py` (repo root) is a shared analysis library (citation regexes), used
  by tests + `rnd/citations/`. Not a runnable script.

## Architecture

**As of June 2026 the droplet is the source of truth.** The pipeline was moved
off the Mac because macOS-specific failures (launchd not firing when the Mac
slept, an iCloud Desktop-sync `.pyc` deadlock, and a nightly 2GB rsync across
the Pacific) kept breaking the daily runs. See `docs/` history / git log around
the move for the full diagnosis.

```
Droplet (104.236.88.45, NYC3, 2 vCPU / 4GB RAM / 2GB swap):
   crawlers/ → documents.db (SQLite, SOURCE OF TRUTH) → uvicorn (read-only ?mode=ro)
   cron (06:00 UTC) → scripts/daily_sync.sh → crawl + classify + publish in place
   nginx + certbot (HTTPS) ───────────────────────────────────────┘

Mac (dev only, OPTIONAL): git push code; pull a DB copy when developing locally.
   The checkout lives at ~/dev/china-governance. It moved off ~/Desktop/claude_code
   (iCloud-synced) on 2026-11-14 by fresh clone, because iCloud was evicting files
   (145k of raw_html/) and timing out git's index.lock writes. Claude Code keys memory by
   path, so the store was copied to ~/.claude/projects/-Users-lelan-dev-china-governance/.
```

- **The droplet's `documents.db` is the source of truth.** Crawlers run *on the
  droplet* (via cron) and write to the same file the web app reads. No rsync in
  the steady state — "publish" is just a local WAL checkpoint + uvicorn restart.
- **`daily_sync.sh` detects which machine it is** via a `.is_production_droplet`
  marker file (gitignored, present only on the droplet):
  - On the droplet: Phase 3 checkpoints the WAL and restarts the web app locally.
    It must NOT rsync to itself (would corrupt the live file).
  - On the Mac (no marker): Phase 3 rsyncs *up to* the droplet, as the old flow
    did. This path is now a manual fallback only — the Mac launchd job is
    disabled (`~/Library/LaunchAgents/com.claude.china-governance-sync.plist.disabled`).
- **Cron on the droplet** runs `daily_sync.sh` at 06:00 UTC. The crontab sets
  `PATH=/root/china-governance/.venv/bin:...` so bare `python3` resolves to the
  venv (where crawler deps live). An atomic `mkdir` lock prevents overlapping
  runs (a classification drain can exceed 24h; the next cron skips while locked).
- **Env on the droplet**: `/root/china-governance/.env` holds the keys (chmod
  600). `DATABASE_URL` is intentionally EMPTY there so the web app uses local
  SQLite. `daily_sync.sh` does `set -a; source .env; set +a` so child processes
  (crawlers, classifier) inherit `DEEPSEEK_API_KEY`.
- Web app caches heavy queries (stats, sites, categories) for 1 hour in-memory;
  the Phase 3 restart clears that cache so new docs appear.
- SSL via Let's Encrypt (certbot auto-renews, ~every 60 days). No expiry date is kept here because
  it goes stale on each renewal; check with `ssh root@104.236.88.45 certbot certificates`.
- The Mac's local `documents.db` is now a stale snapshot. To develop locally,
  pull fresh: `rsync -az root@104.236.88.45:/root/china-governance/documents.db ./`
- **Railway Postgres removed (June 2026).** The web app is SQLite-only; all the
  Postgres sync scripts and the asyncpg dependency were deleted. NOTE: the
  Railway DB credential was committed to this PUBLIC repo's history (in the old
  `scripts/setup_droplet.sh`), so it must be considered compromised — the Railway
  project should be deleted/rotated to invalidate it.

### Off-droplet backups (DigitalOcean Spaces)

The droplet's `documents.db` is the ONLY full copy of the corpus (the Mac copy
was deleted; `backups/*.csv` are recovery *manifests*, not the data). To remove
that single point of failure, `daily_sync.sh` Phase 3c backs both DBs up
off-droplet after each publish:

- **`scripts/backup_db.py`** — `VACUUM INTO` (consistent snapshot, not a torn
  `cp` of the live WAL DB) → gzip → upload to **DO Spaces** (`china-governance-backups`,
  nyc3, S3-compatible). Backs up BOTH `documents.db` (~4GB → ~1.9GB gz) and
  `officials.db` (the hardest to reproduce — needs the Mac Excel seed).
- **Retention:** `daily/` keeps 7, `weekly/` keeps 4 (Monday promotes to weekly).
  Pruning needs the Spaces key to have **Delete** perm (it's a Limited-Access key
  scoped to this one bucket).
- **Creds:** `SPACES_KEY` / `SPACES_SECRET` in the droplet `.env` (chmod 600);
  `SPACES_REGION` (default nyc3) / `SPACES_BUCKET` (default `china-governance-backups`)
  optional. Phase 3c SKIPS cleanly if the keys are absent (so a Mac run is a no-op).
- **Report:** the nightly Telegram report shows `Backup → Spaces: true/false`.
- **Restore:** download `daily/documents-YYYYMMDD.db.gz` → `gunzip` → it's a plain
  SQLite file. Point `SQLITE_PATH` at it, or replace `documents.db` + restart.
  Verified 2026-07-13: a downloaded backup passes `PRAGMA quick_check` and matches
  the live row count.
- Manual run: `set -a; source .env; set +a; python3 scripts/backup_db.py`
  (`--dry-run` = VACUUM+gzip locally, no upload; `--db documents.db` = one DB).

### officials.db (separate dataset — Officials page)

`officials.db` (~250MB, 2,181 officials) is a SEPARATE SQLite file the web app
opens read-only alongside `documents.db` (`web/database.py:OFFICIALS_PATH`).
Tables: `officials`, `career_records`, `overlaps`.

- **Built by `crawlers/baike.py`** — crawls Baidu Baike (baike.baidu.com) bios
  of CPC Central Committee members, extracts career text.
  - `python3 -m crawlers.baike` (crawl) → `--parse` (extract career_records)
  - `scripts/compute_overlaps.py` builds the `overlaps` table
  - `scripts/fix_baike_collisions.py` fixes name-collision mismatches
- **Career parser rewritten 2026-11-25** (`crawlers/baike_career.py`, stdlib only,
  `tests/test_baike_career.py`). `career_records` is now ONE ROW PER HELD POST BODY and
  `organization` is a canonical key (北京市委 / 北京市政府 / 浙江省委组织部 / 清华大学), so a
  line like "中央政治局委员，北京市委书记" yields a row in each body and the overlap builder
  pairs by key equality. The old parser required `Y.M-Y.M` + whitespace: a comma after the
  range, `——`, `Y年-Y年`, and every open-ended `2022.10-` line parsed to nothing (527 of
  2,155 crawled officials had ZERO records). Also: `--reextract` rebuilds
  `baike_career_text` from the STORED `baike_html` paragraph by paragraph, because the
  first extraction cut every line at each inline `<span>`/link (1,645 texts changed).
  Rebuild a COPY, never the live file:
  `python3 -m crawlers.baike --db COPY.db --reextract --parse && python3 scripts/compute_overlaps.py --db COPY.db`.
  Known limits: narrative biographies (pre-1980s figures) parse poorly; ministry-level keys
  are coarse (two people in different departments of 财政部 "overlap"); some pages are the
  WRONG PERSON (黎明 640 and 张杰 are the singers), unmeasured.
  **Open-ended cap hides CURRENT co-tenure (found 2026-11-29, FIXED 2026-11-30):** a post with no end
  that began more than 5 years before the crawl counted only 2 years, so 陈吉宁-龚正 in Shanghai
  (2022-2026) was absent. `compute_overlaps.current_flags` now runs such a post to the bio's OWN
  crawl date when it is the official's last dated line, an explicit open range with no bracketed
  end of its own, begun <= 10 years before the crawl, holder <= 70, AND the page cites a source
  <= 24 months old (`page_freshness`; without that gate half the extensions were stale bios:
  王作安, 王安顺, 江泽林, 王晓初). Measured on the live file: +9 overlap rows, 0 removed, 11 extended.
  **Disambiguation (2026-11-30):** 196 of the 2,155 stored pages are Baike DISAMBIGUATION lists, not
  bios, and all parse to 0 records (何立峰, 李干杰, 夏林茂; 16 are 20th CC). `pick_cc_lemma` resolves
  43 of the 196 from the stored list alone; the rest need a row in
  `data/officials/baike_overrides.csv` ((name, birth year) -> lemma URL; also pins 张杰 / 黎明 away
  from the singers). id 2113 陈杰 IS the seed's man (b.1965, 20th CC alternate, 同济 / 哈工大); the
  Shanghai 副市长 陈杰 (b.1969) is a separate, non-CC row, which needed the officials table's
  `name_cn UNIQUE` replaced by (name_cn, birth_year). **baike.baidu.com returns HTTP 403 + 百度安全验证
  to the crawler from BOTH the droplet and the Mac (2026-11-30)**; pages were read in a browser and
  loaded with `scripts/rnd/officials/add_from_capture.py`. Rebuilt copy: `/root/cg-officials/officials.new.db`.
- **Seed input**: `~/Downloads/CPC_Elite_Leadership_Database.xlsx` (manual,
  Mac-local, NOT in the repo). The crawler reads this list to know whom to crawl.
- **NOT part of the daily pipeline** — `daily_sync.sh` only checkpoints it, never
  rebuilds it. The live copy is a static April-7 snapshot. To refresh: rebuild on
  the Mac (needs the Excel seed), then manually push:
  `rsync -az officials.db root@104.236.88.45:/root/china-governance/officials.db`
  and restart the web app.

### Scoring Pipeline (no LLM)

Three algorithmic scores computed locally via `scripts/compute_scores.py`:
- **citation_rank**: Weighted inbound citation count (central=3x, provincial=2x, municipal=1.5x). PageRank-like.
- **algo_doc_type**: 19 document types from title regex (regulation, policy_issuance, action_plan, subsidy, explainer, etc.)
- **ai_relevance**: 0.0-1.0 keyword density score. Weighted terms (人工智能=10, 大模型=9, 算力=7...) with diversity bonus. Normalized by doc length.

Browse page supports filtering by doc type, AI relevance threshold, and sorting by citation rank or AI relevance.
- **Raw inbound beside rank (2026-10-06):** `doc_inbound(doc_id PK, inbound, edges)` is
  built by `scripts/build_site_stats.py` (one `GROUP BY target_id` pass over `citations`,
  ~1s, nightly Phase 2c after the citations rebuild); `inbound` = distinct citing docs,
  self-cites dropped. Shown next to `citation_rank` on browse/document/lens/annotations
  ("3307.5 · 2143 cited"), `?sort=inbound` on browse and `/api/v1/documents?sort=`. Why:
  the 3x-central weighting in `citation_rank` still shapes the top-30 (19/30 overlap with
  the raw ranking, `docs/research/citation-network-structure.md`); readers should see both.

### Classification (DeepSeek API)

Documents are classified via DeepSeek API (`scripts/classify_documents.py`) — adds English title, summary, doc_type, policy_significance, references_json. Cost: ~$0.50/1k docs, concurrency 2 max (higher silently rate-limits with empty responses, not 429s).

**(2026-10-07) A THIRD of all classification calls were failing silently, and had been since
the 07-25 `deepseek-v4-flash` migration** (20-37% err in every nightly log back through
mid-September). Root cause, proven by probe in `docs/working/qa-classification-failures.md`:
v4-flash is a **reasoning** model and bills reasoning tokens against `max_tokens`, which was
2,000 — so 19 of 20 sampled calls returned `finish_reason="length"` with
`reasoning_tokens == completion_tokens == 2000` and **empty content**. It was a coin flip on
reasoning length, not a document property: documents that succeeded one night failed 9/10 on
re-send, and body length/site/script do not discriminate (the prompt hard-truncates bodies to
1,500 chars, so context overflow was never possible). The code then treated empty content as a
content filter and skipped it silently ("likely content filter. Skip silently."), leaving
`classified_at = ''` so the document was re-sent every night forever. **Fixed (`1511b81`):**
`max_tokens` 2,000 → **12,000** with one 24,000 retry on `finish_reason="length"`; every
failure now carries a reason (`empty_content_length`, `content_risk`, `json_unsalvageable`,
`http_error`, `timeout`, `rate_limit_exhausted`), logged at WARNING with the doc id and tallied
in the progress line; failures persist to **`classify_failures(doc_id, reason, attempts,
first_seen, last_seen)`** (a side table, not a `documents` column — see the compute_scores
overflow-page lesson below), where `content_risk` is terminal and `attempts >= 3` is skipped
unless `--retry-failed`. `--init-schema` creates the table; `--dry-run` now opens the DB
read-only. Validated live: 4 of 5 previously-failing documents classified on the FIRST call at
12,000. Cost: +$0.0031/doc (~+$225/yr of productive spend, replacing ~$160/yr of pure waste);
`max_tokens` is a ceiling, so the ~70% of documents that already finish under 2,000 cost the
same as before. A one-off `--retry-failed` backfill of the ~1,864 unclassified docs is ~$11. As of June 2026 the droplet's nightly `daily_sync.sh` Phase 2 runs this UNBOUNDED (no `--limit`), so it drains the full backlog (~156k docs, ~$78, ~40h) on the first reliable run, then only touches new docs. The `mkdir` lock keeps the next day's cron from piling a second classifier on top.

## A recurring bug shape: a hand-maintained table silently bounds a measurement

Six times now a result has turned out to describe one of our own lookup tables rather than the
corpus. The table is never wrong about what it contains; it is wrong about what it OMITS, and the
omission is invisible because the code returns a clean answer either way.

| table | what it omitted | the measurement it silently bounded |
|---|---|---|
| `data/source_ontology.yaml` | 231 of 510 site keys | "Other / unclassified" held 22k docs and the exclude-news filter missed them (fixed 2026-10-07 with an `admin_level` fallback) |
| `geo.DISTRICT_CITY` | every Wuxi division | 1,163 Wuxi district docs had NO province, so the same-province gate dropped them from every provincial comparison |
| the 文号 registry (via `AMBIGUOUS_DOCNUM_PREFIXES`) | 无锡 has no entry at all | `惠府` resolved to 惠州市, putting 22 Wuxi docs in Guangdong |
| `build_doc_identity.KNOWN_LOCALITIES` (54 names, seeded from `_PROV_MUNI` + the 文号 registry) | `无锡市`, because Wuxi has no 文号 entry | `localize()` cannot place a Wuxi title, so `localized_of` fires on **2** Wuxi pairs against **44** Suzhou — and `pair-channels.md`'s renaming-channel floor is therefore a floor on the TABLE, not on the corpus (found 2026-10-08). **RESOLVED and verified 2026-10-09.** The seed became `geo.CITY_PROVINCE` (354 prefecture-level divisions) with the 文号 registry only adding on top, and the second Wuxi merge then supplied the missing 1,707 documents. Measured after both: **wuxi 42 localized pairs of 3,916 docs (1.07%) against suzhou 55 of 4,919 (1.12%)** — the two cities now behave identically, exactly as the entry's own reasoning predicted before the evidence existed. Province resolution closed too: 5,840 of 6,584 Wuxi documents resolve to `js`, where 1,163 district documents previously had none. `pair-channels.md`'s renaming floor is now re-measurable |
| `citations` title index / `_best_core` floors | short folded titles | see the length-floor section below |
| **`doc_search`'s trigram tokenizer (a 3-character minimum)** | **every 1-2 character term** | a 2-char query returns a clean **0**, and because it is silent it can **reverse a comparison** — not merely hide a count. Measured 2026-10-09: testing whether the 尽职免责 blame-shield belongs to lending or to funds, the lending contexts 信贷 / 贷款 / 银行 (all 2 chars) returned **0 / 0 / 0** from the trigram index while the fund contexts 创业投资 / 股权投资 / 引导基金 (3-4 chars) returned **28% / 24% / 18%** — a clean, confident "it's about funds". Routed to `doc_search_seg`, the true answer is the opposite: 融资 **59%**, 银行 **50%**, 贷款 **49%**, 信贷 **41%**. **Rule, now enforced in code rather than stated: use `scripts/rnd/analysis/fts.py`.** `term_ids` / `term_counts` / `cooccurrence` route by length (`len(term) >= 3` → `doc_search`, else `doc_search_seg`), report which index answered, and **raise** if a caller forces an index that cannot see the term. `doc_search_seg` fails the other way, returning 0 for a jieba-splittable compound like 跨境人民币 or 耐心资本, so neither index is the safe default. Both blind spots are pinned in `tests/test_fts_routing.py`, including a test that the fixture's trigram index really does return 0 for a 2-char term — the premise, not just the wrapper. `web/services/documents.py` was always correct (it tries the segmented index first and falls back to trigram only at >= 3 chars); the bug lived purely in ad-hoc analysis, which is why the fix is a shared module. 6 occurrences in one session before it was tooled (美元, 李强, 让利, 容错, 劣后, and the reversed comparison above). **Audited 2026-10-09: no memo is affected.** Every FTS-counted term in `docs/research/` is ≥3 characters — `attention-campaigns.md` had already written the rule down ("counted via the `doc_search` trigram FTS for the terms of 3+ characters"), `wenhao-denominator-wuxi.md` queries only 锡政发-style 3+ prefixes, and the other hits are a generic FTS5 example. The trap bit **ad-hoc session queries**, not the published work. **A THIRD blind spot, found 2026-10-09: a short term jieba does not treat as a word is invisible to BOTH indexes.** `约谈` is 2 characters (trigram cannot match it) and is not a jieba token (the segmented index cannot either), yet `LIKE` finds it in **116 titles** — while `问责`, also 2 characters, DOES tokenize and returns 4,266. So term length alone does not predict it, and a routed zero must be **diagnosed**, not trusted: `fts.diagnose_zero()` now answers "NOT absent: LIKE finds N titles" versus "absent: LIKE finds 0 either", and `fts.report()` prints that automatically under any zero. Note also that **`LIKE` has no length floor** (`title LIKE '%转发%'` returns 6,257, `'%美元%'` 596), so a memo counting by LIKE is safe at any term length; the floor is purely an FTS property |
| `extract_pdf_text.py`'s selection markers (`附件`/`点击`/`下载`) | a body that is JUST the attachment's filename | PBOC publishes pre-2020 docs as a PDF whose only on-page trace is a link whose text IS the document title, so the extracted body reads like prose: it carries none of the three markers (invisible to the PDF pipeline) AND counts as "already stored WITH a body" (no backfill revisits it). 360 of 541 `pbc` docs; fixed 2026-10-08 at the source by labelling the stub `附件：…` in `crawlers/pbc.py:_body_of` rather than widening the marker list for every site |

*(A seventh instance, found 2026-10-09 — and its size was **overstated tenfold on first telling**,
which is itself the lesson. The body-tail trim (`scripts/trim_body_tails.py`) is **correct**:
hand-checked on its 8 most aggressive rows, every removal is pure CSS/JS. It leaves 1,576 documents
under 200 characters, and I first recorded that as 1,576 **effectively bodiless** rows. Measured
properly — strip the title AND the metadata boilerplate (日期/来源/字号/打印…), then ask whether any
content remains — the real number is **163**. The rest are short but genuine (title + date + source
+ a line or two of notice).*

***A length cutoff cannot be used here, and that is the transferable part.*** *The content-free set
spans **26-158 characters**, and any cutoff that captures it also captures **758 rows that do have
content** — so the 200-char threshold I eyeballed would have had a ~90% false-positive rate. The
criterion has to be **functional** (nothing left after removing the title and the metadata), not a
length. Examples of the real 163: `习近平同阿塞拜疆总统阿利耶夫通电话` + date + 来源：新华社 + 字号
widgets — gov.cn news stubs whose body never extracted. At 163 rows this is a minor follow-up, not
the significant issue the first telling implied. Mitigation unchanged: run the trim **with**
re-extraction, not `--no-reextract`.)*

**Rule:** when a per-jurisdiction or per-site number looks like a finding, check whether the
jurisdiction is in every table the path touches before believing it. The tell is an ordering that
reverses when you change denominator: Wuxi titles carry their city name MORE often than Suzhou's
(43.2% vs 54.1% lack it) yet Wuxi's renaming channel fires 20x less, which is impossible as a fact
about Wuxi and obvious as a fact about a 54-name set. Prefer deriving these tables from a table
that is already complete (`CITY_PROVINCE`, `sites.admin_level`) over hand-maintaining a second one,
and where a hand list must exist, make the unmapped case return None loudly rather than guessing.

## A recurring bug shape: a rule validated on the population where it does NOT fire

The precision of a heuristic is meaningless until you know *where it fires*. Twice now a flag has
been hand-checked carefully and still shipped wrong, because the check ran on the sites or rows
the rule barely touches.

| rule | where its precision was measured | where it actually fires | what shipped wrong |
|---|---|---|---|
| `build_doc_identity` crawl-stamped dates (A4) | two Jiangsu sites | 76 sites, mostly shallow archives | "74 sites / 27,915 docs crawl-stamped" — the rule was detecting shallow archives, not stamped dates |
| `base.BODY_GRAPHIC_TITLE` → terminal `image_only` | `gov` (10 → 0 false matches) and `miit` (15 → 2) | **`bj`, ~93% of the class**: 1,268 bodiless vs 107 has-body rows carry the cue | a single transient extraction failure permanently retired a text-bearing document (found and fixed 2026-10-08) |
| the `finmedia`/`ingest_urls` extractor's CJK thresholds | Chinese article pages, where every rule fired correctly | **every non-Chinese page**: Business Recorder, Zhong Lun, Bloomberg Law, govinfo | `extract_title` required >= 4 CJK so NO English page could ever yield a title (277 KB fetched, perfectly usable `<title>`, returned `""`), and `extract_body` gated paragraphs on CJK alone so 15 English `<p>` of ~250 chars and 170 of up to 1,260 both extracted to ZERO. 15 of 62 brief URLs failed; after the fix 5, all hard WAF/paywall blocks (2026-11-05) |

**Rule:** before trusting a flag's precision, run `GROUP BY site_key` (or by jurisdiction, or by
whatever the rule's population is) on *where the flag fires*, and hand-check the largest bucket,
not a convenient one. The tell in the Beijing case: the two validation sites had **zero** bodiless
rows carrying the cue, so the measurement that looked like 0% false positives was really 0 trials.
A second tell is a cue the site uses for two things at once — Beijing publishes an infographic,
an audio reading and the full text of one document on a single page titled
`一图读懂、音频解读：…关于印发《X》的通知`.

**And weigh the consequence, not just the precision.** `image_only` was terminal because it
"provably cannot yield text", which bought 1 fetch per row instead of 3 — about 2,536 fetches
once, roughly an hour, one time. The ledger's recurring saving (~21 min/night) comes entirely
from the attempt CAP, which applies to every reason. A one-time hour was buying the permanent,
silent loss of a document. Prefer a cap you can lift (`--retry-bodies`) to a verdict only an
explicit requeue reopens, and reserve genuine terminality for verdicts that come from the data
itself rather than a guess — `pdf_only` reads the URL's suffix, which is why it stayed terminal.

## An anchor string copied from a rendered view, not from the file

Twice in one sitting (2026-10-08) an edit script asserted on a string reconstructed from how a
file *looked* rather than from its bytes, and the file had the sentence **wrapped across two
lines**:

```python
old = "FIX = precompute a `site_stats` table nightly (an index can't help; the aggregate ...)"
assert old in s          # fails: the file breaks after "can't"
```

Both times the assert was the FIRST of several, the write happened at the END of the script, and
so **nothing at all was written** — while the commit that followed described the edit as done. The
second instance was the *verification* of the first: `grep -c "<phrase>"` for a phrase my own
replacement text had wrapped, which printed `0` and, because `grep` exits 1 on no match, silently
truncated the rest of an `&&` chain of checks.

**A third form of the same bug, found 2026-10-09 and the most dangerous so far: an
indentation-insensitive anchor is a SUBSTRING of every more-deeply-indented copy of the same
statement.** `"        processed += 1\n"` (8 spaces, loop level) is contained in
`"            processed += 1\n"` (12 spaces, inside an `if`), so `str.replace(a, b, 1)` aimed at the
loop level silently rewrote a nested block — splitting it and **stealing its `continue`**. Combined
with `0 % 25 == 0` being true, the resulting loop printed 277 KB of identical progress lines and
silently skipped **3,654 of 4,164 rows**. Nothing was corrupted; rows were dropped, which is worse
than a crash because it looks like a completed run.
- **Verify the line EQUALS what you expect, do not merely search for it.** Split the file into lines
  and `assert lines[i] == want` before touching anything, then rewrite the region whole. A
  `.replace()` on an indented statement cannot distinguish nesting levels.
- **Duplication is what let it hide.** Three inline copies of the same progress block meant there
  was no single place to notice a stolen `continue`. Collapsing them into one `_progress()` helper
  made the structure readable, and `tests/test_host_breaker.py` now asserts there is exactly ONE
  progress print site — a structural test, not a restated rule.

**Rules.** Read the anchor out of the file (`python3 -c "print(repr(open(f).read().split(chr(10))[N]))"`)
before writing an edit against it. Verify a landed edit with `grep -cF` on a short **single-line**
substring, and run each check as its own command, never chained with `&&` after something that can
legitimately return 0 matches. And when an edit script makes several replacements, let it write
nothing unless **all** anchors matched (the loop above does this deliberately) — a partial write is
worse than no write, because the commit message will describe the whole change.

## Pre-register a named test, not an aggregate

Measured 2026-10-09. Three precision fixes were registered before a rebuild with a predicted
aggregate effect (resolution 52.97% → ~52.1%, ~4,960 fewer resolved edges) **and** three named
targets expected to go to zero. The rebuild ran:

* **the named targets were exact** — 政府工作报告 283 → **0**, 房屋征收补偿决定书 95 → **0**,
  广东省自然资源厅 466 → **0**, settling both fixes beyond argument;
* **the aggregate moved the other way** — resolved edges **rose** 310,136 → 344,049 and resolution
  fell only 0.14 pp, because the same window's classification drain added ~65,770 `llm` reference
  edges resolving at **60.4%**, swamping ~5,000 removals.

The prereg even said "the net resolution number will not be interpretable" and still got it wrong,
because it named one offsetting factor (a crawl that did not run) and missed the bigger one: **the
drain was a reference *source*, not only a blocker.**

**Rule:** an aggregate is a prediction about everything happening at once, so it is only as good as
your inventory of everything happening at once. A named target is a prediction about **your own
change**. Register both if you like, but let the named one decide. `docs/working/prereg-next-rebuild.md`
is the worked example.

## A scale-free validator cannot catch a consistently wrong extraction

Measured 2026-10-09 on the 三公经费 parser (`docs/working/sangong-dataset.md`). The 公开07 表
asserts its own accounting identity — `total == out + car + host`, and `car == buy + run` — and I
reasoned that this made a label grab trustworthy: "a wrong number essentially never balances." It
does, because **the identity is scale-free**. `3 == 1 + 1 + 1` satisfies it exactly, so a parse
built from the table's own **column numbers** (`1 2 3`) or its `一、二、三` enumerators validates
perfectly. 1,317 of 1,868 bad rows had `out == car == host`, and a run I had already reported as a
dataset (3,643 rows, composition 公务用车 60% / 因公出国 32%) was about **half phantoms**. Four
further cleanup rounds — a header-row guard, a column-number-run floor, a granularity bound —
took it to **1,640 rows at 74% / 16%**, and every intermediate version passed the identity on
every row it emitted. I had even patched the *year*-shaped version of the same hole (excluding
bare integers in [1990, 2035]) and concluded the hole was closed — the enumerators sit **below**
that window.

**The fix was never a wider number filter.** It was reading table **geometry**: two or more field
labels sitting between the anchor and the first figure means the anchor is a **header row**, whose
labels then point at the *next* row's figures. The bar is two and not one because a real layout
prints exactly one (`一、因公出国（境）支出 300 …`).

**And the proof that a row is an artifact was REPETITION, not the identity.** `7.0 1.0 3.0 3.0`
appeared verbatim for 江门市政府办公室, 大鹏新区发展和财政局, 深圳市住房和建设局 and
广州市人民政府办公厅. Unrelated units cannot coincidentally spend identical amounts, so the
numbers had to be the 公开07 schema read as indices (合计 = 出国 + 用车小计 + 接待, i.e.
7 = 1 + 3 + 3). **An exactly-repeated row across unrelated entities is a schema, not data** —
a cheap test worth running on any extracted panel: `GROUP BY` the full value tuple and look at
what recurs. The complementary bound is **granularity**: published 三公 figures carry two
decimals by convention and an index never does, so "all four figures whole and <= 12" rejects
markers while leaving genuine small rows (7.14万元) alone. A bound on granularity is not a
bound on scale, and this family of bug needs both.

**Rule:** a validator that checks a relation *among extracted values* says nothing about whether
the extraction picked the right values. Before trusting one, ask what degenerate input satisfies it
— for any homogeneous relation, the all-equal and all-zero cases do — and add a bound that is
**not** expressible in the relation (a scale bound, a plausibility range, or the source's layout).
Then test the degenerate case explicitly: `tests/test_sangong_table.py` asserts that a row reading
`2022 = 2022 + 0 + 0` is rejected while `2022.00` with a decimal is still money.

*Related:* "Pre-register a named test, not an aggregate" above. The aggregate here (3,643 rows,
which looked like 23x the naive regex) is exactly what hid the defect; the thing that exposed it was
a **named** synthetic case written while testing — a header row whose components happened to sum to
its total.


## An edit script must be able to fail its own commit

Twice (2026-10-08, 2026-10-09) a commit message described a file change the commit did not contain.
Both times the edit script did the right thing — it checked its anchors and **wrote nothing** — and
both times `git commit` ran anyway, because the commands were newline-separated rather than
`&&`-chained. An all-or-nothing write protects the **file**; it does not protect the **commit
message**, which is what a reader trusts later.

**Chain them, and have the script print a sentinel the chain depends on:**

    python3 - <<'PYEOF' && echo EDIT_OK && git add FILE && git commit -F - <<'MSG'

Three traps, every one of them hit while writing this very section:

1. **The anchor taken from somewhere other than the file.** Copied from an earlier replacement
   string it misses the file's line wrapping; copied from a subagent report or a rendered view it
   may not be in the file at all (that is how the first attempt at this section failed). Read it
   with `repr(open(f).read().split(chr(10))[N])` first. See "An anchor string copied from a
   rendered view".
2. **The commit not gated on the edit** — the shape above.
3. **The heredoc delimiter appearing inside the content.** A script whose text contains a bare
   `PY` line terminates a `<<'PY'` heredoc early and fails with a confusing
   `unterminated triple-quoted string literal`. Use a delimiter that cannot occur in the body,
   which is why the example above says `PYEOF`.

4. **Two heredocs in one `&&` chain are filled in OPERATOR order, not in the order you typed the
   bodies.** `python3 - <<'PYEOF' && git commit -F - <<'MSG'` consumes the FIRST body for `PYEOF`
   and the second for `MSG`, whatever order they appear in below. Writing the commit message first
   therefore pipes it into `python3 -`, which dies on whatever the message happens to contain — here
   `SyntaxError: invalid binary literal` on a commit hash `0b1ff96`, a confusing error with no
   relation to the script. **One heredoc per command**: write the file in one invocation, commit in
   the next.

Traps 1, 3 and 4 each cost one attempt here, and **all were caught by trap 2's fix**: the gate
refused to commit, so the only cost was a retry rather than a false commit message.

## A watcher must not match itself

`pgrep -f PAT` tests PAT against the full command line of **every** process, including the shell
running the `pgrep`. So this, which I have written three times on the droplet, never exits:

```bash
while pgrep -f "crawlers.govcms --site jsrd" | grep -qv $$; do sleep 30; done   # WRONG
```

Both the outer `bash -c` and the inner one carry that string in their own command lines, and
`$$` excludes only one of them, so the loop sleeps forever and whatever followed it never runs.
Found 2026-10-08: three such chains had been sleeping for hours and one was holding a pending
`build_site_stats.py`. The `[j]srd` bracket trick DOES work here (`pgrep -f` takes a regex), but
prefer a pattern the watcher cannot contain:

```bash
while pgrep -f "python3 -m crawlers.govcms --site jsrd" >/dev/null; do sleep 30; done
```

This is the same family as the other wrapper failures logged in
`memory/feedback_subagent_orchestration.md` (a `tail -1` truncating a traceback, a `for` loop
exiting 0 over nine crashed sites, `$?` after a pipe). Two more for the list, both from
2026-10-08: **`timeout` does not exist on macOS**, so `timeout 900 python3 -m pytest …` fails with
`command not found` and a wrapper that prints a count sees nothing; and **`${PIPESTATUS[0]}` is a
bash-ism** — under zsh it expands to empty, so a guard built on it silently never fires (zsh
spells it `${pipestatus[1]}`).

**A second form of the self-match, found 2026-10-10 and it sent a diagnosis to the wrong**
**process.** `nohup CMD > log 2>&1 &` inside `ssh '...'` leaves a **`bash -c` wrapper** alive whose
own command line contains the full command text. So `pgrep -f "[e]xtract_pdf_text.py" | head -1`
returned the WRAPPER, not the Python process, and the `ss -tnp | grep "pid=$P"` built on it showed
**zero sockets** for a run that in fact held an ESTABLISHED connection — i.e. the evidence said
"not downloading" when it was. The bracket trick does not help here, because the string being
matched is in a *different* process. **Resolve the pid by the interpreter, not by the script**
(`pgrep -f "python3 scripts/extract_pdf_text.py"`), or read `/proc/<pid>/cmdline` and check it
starts with the interpreter before trusting anything derived from that pid. The tell: the wrapper
shows `00:00:00` CPU and `wchan = do_wait`, which is a process waiting on a child, never a worker.

**And a backgrounded Python redirected to a file is UNOBSERVABLE unless you unbuffer it.**
Twice on 2026-10-10 a run looked dead — an empty log after 15 and then 32 minutes — while it was
working, because `print()` block-buffers when stdout is not a tty. Worse, **the buffer is lost
when the process is killed**, so the diagnostic output never arrives at all. Progress had to be
measured from the DATABASE (counting candidate rows that had left the work set) rather than from
the log. Pass `python3 -u`, or set `PYTHONUNBUFFERED=1`, or `print(..., flush=True)` on the
progress line — `extract_pdf_text.py` now does the last. And when a long run looks stalled, the
three cheap facts that actually distinguish stalled from silent are **CPU time** (`ps -o time`),
**WAL size** (frozen bytes = no commits) and `/proc/<pid>/wchan`; an empty log proves nothing.

## A recurring bug shape: length floors measured on a NORMALIZED string

Four separate bugs this project has shipped are the same mistake (the fourth was predicted
here before it was found, which is the point of naming a pattern): **a minimum-length guard applied to a string AFTER normalization stripped
characters from it.** Chinese statute names are the trap, because `中华人民共和国` is 7 characters
and every normalizer folds it away.

| where | the floor | what it silently refused |
|---|---|---|
| `extract_citations.TitleMatcher` exact tier | `len(ref) >= 8` | 城乡规划法 (5 after folding) never got an exact match, so containment won and credited the law's 2,139 citations to a provincial doc that merely embedded its name (the Oct 2026 "proxy target" bug) |
| `extract_citations` title index | `WHERE LENGTH(title) >= 8` | 1,661 held titles of 5-7 chars were never candidates at all (广东省公路条例 held 0 citers while sitting in the corpus 4 times) |
| `build_doc_identity._best_core` | `KEY_MIN = 6` on the folded core | every national statute got NO `instrument_key`, so all copies stayed `instrument_role='unique'` and nothing pooled (found 2026-10-07) |
| `citation-network-structure.md` Appendix pooling (analysis code, not production) | a 5-char floor on the folded title | 民法典 and 预算法 fold to 3 characters once 中华人民共和国 is stripped, so the memo's own pooled authority statistics never pooled them (found 2026-10-08 during the A1 re-base). Note the resolver's title index is safe here because its `LENGTH(title) >= 5` floor reads the RAW title, 10 characters for 中华人民共和国民法典. **CLOSED 2026-10-09 by superseding the method, not patching the floor:** the memo now directs readers to `instrument_inbound`, which pools via `doc_identity` with no folded-title floor and additionally drops pool-level self-cites. Re-measured there the Q3 headline is confirmed and slightly steeper (top 1% **62.5%** vs 61.6% corpus-nodes-only; Gini 0.965; never-cited 87.7%), and the cost of the floor is visible: 民法典 holds **413 inbound across 7 copies of which only 1 carried weight** |


**Rule:** measure a length floor on the string the user wrote, not on the string your
normalizer produced; or exempt the shapes you know fold short (`法|法典|条例|修正案`) with an
explicit gate. If you add such a gate, check what else it admits — the 2026-10-07 fix had to
exclude `中华人民共和国国务院令` because 20 *unrelated* State Council orders share that one title,
so the 令/声明 is the vehicle, not a name.

A second, related lesson from the same fix: a window measured from "the latest copy of any
level" lets a low-level repost **bridge** two editions. A 北京市统计局 repost of 监察法 put the
2024 amendment 212 days after the 2018 edition's tail and merged them. Measure an edition window
from its **anchor** (the latest copy at or above the edition's own level): a bureau's repost
cannot open an edition, so it must not extend one.

## A heuristic standing in for evidence, once the evidence is already in hand

Found 2026-10-09, after **two wrong hypotheses of mine** — which is the part worth keeping, because
I wrote the first one into this file as though established and had to delete it.

**The symptom:** 商务部公告2026年第11号 is held twice with a byte-identical title, the same date, the
same site and a poolable `genre='other'`, yet both copies carry `instrument_role='unique'` and
distinct `instrument_id`s. 19 of 25 duplicate-title 公告 groups (52 documents) pool nothing. The
measured consequence: an entity count summed over rows reads **454** where the deduplicated truth is
**338** (`geoeconomic-pressure-instruments.md` §3).

**What it is NOT**, both disproven rather than argued:
- **not the `KEY_MIN` length floor.** `_best_core` returns a long core for these titles — it falls
  back to the whole normalized title when `_title_cores_of_title` yields no 《X》 candidate, so
  `instrument_key` is non-empty. I had recorded this as a fifth length-floor instance; it is not
  one, and the row has been removed from that table.
- **not `instrument_kind='housekeeping'`.** These rows do carry that label (wrongly — an
  entity-listing 公告 is not housekeeping), but `instrument_kind` is only derived and stored; the
  pooling path never reads it.

**What it is:** `assign_instruments` requires a sub-pool to span **two distinct sites**
(`len({m["site"] for m in part}) < 2 → continue`). Every duplicate here is on one `site_key`,
because mofcom's main site and its export-control subdomain are crawled under the same key, so one
instrument held twice reads as two.

**The shape worth naming:** the two-site rule is a *heuristic* for "are these really one text",
and it runs AFTER `split_by_docnum`, by which point the members of a part already share an
**explicit 文号** — direct evidence of being one instrument, strictly stronger than the heuristic
standing in for it. A guard that ignores the better evidence it already has will keep being wrong
in the cases where that evidence exists. **Rule: when a heuristic and an identifier disagree,
the identifier wins; and check whether the identifier was already computed upstream before
reaching for the heuristic at all.**

**A third instance, 2026-11-06, in TEXT structure rather than in SQL.** Splitting a statute
body on `第N条` over-counts badly, because statutes cross-reference their own articles
mid-sentence (`违反第二十一条规定`): 网络安全法 split to **109** blocks against its real 81,
电信条例 to **98** against 80. Whitespace is not the discriminator — these bodies are
flattened extractions with no reliable paragraph breaks. The document's own **numbering**
is: a real article header is the first `第一条` and every later one is exactly prev+1, which
a backward reference can never satisfy. After the fix every count matches the published
total (数据安全法 55, 个人信息保护法 74, 反电信网络诈骗法 50). `scripts/rnd/dossier/dump_texts.py`.

**And its sibling, from the same sitting: a relevance rule that selects 95% of a statute is
not selecting.** Choosing "the articles this notice relies on" by matching the notice's own
operative terms kept **64 of 81** articles of 网络安全法 and **71 of 74** of 个人信息保护法 — a
measure describing the measure. It was also answering a question the source does not pose:
the notice cites its authorities wholesale (`依据…等相关法律法规规章`) and names no article,
so a "relied-on set" would have invented precision the document does not carry. **When a
selection rule keeps almost everything, check whether the thing you are selecting for exists
in the source at all before tuning the rule.**

## SQLite Concurrency Rules

- **WAL mode** is enabled. Multiple readers + 1 writer works fine.
- **`busy_timeout=30000`** (30s) is set in `crawlers/base.py`.
- **Writer count is not the limit — transaction HOLD TIME is.** Two writers are
  fine only if both commit quickly. A crawler that commits every 20–50 docs with
  multi-second HTTP fetches between rows holds the write lock for minutes, and
  `busy_timeout=30000` is then just a 30-second delay before `database is locked`
  (measured 2026-10-07: 9/13 `gkmlpt --backfill-bodies` runs died on their UPDATE
  while `crawlers.gov --library --deep` was writing — after paying for the fetch).
  So: **do not start a second writer against `documents.db` while a long-running
  deep crawl or the nightly is in flight** — use the `--db documents_new.db` +
  `merge_db.py` workflow instead. Any loop that writes rows it paid network time
  to obtain MUST use `base.write_with_retry` / `commit_with_retry` (bounded
  backoff → log → skip the row), commit incrementally, and exit non-zero when
  anything was skipped, so a wrapper `for` loop cannot swallow the failure.
  `busy_timeout` itself was audited on every connection in `crawlers/` and
  `scripts/` and was never the gap; `tests/test_write_contention.py` now has a
  static scan that fails if a new `sqlite3.connect` appears without it.
- Web app opens DB read-only (`?mode=ro`) — never blocks crawlers.
- **Double quotes in SQLite are IDENTIFIERS, not string literals.** `SELECT "localized_of", COUNT(*)
  FROM doc_identity` returns the **column** `localized_of`, not the label — because SQLite resolves a
  double-quoted name as a column when one exists, and only falls back to treating it as a string when
  it does not. So a hand-written labelled report "works" for every label that happens not to collide
  with a column name and silently prints data for the one that does (hit 2026-10-09 while capturing
  a pre-rebuild baseline: the row read `142099|2014`, a document id where the label should have been).
  **Use single quotes for string literals**, always, and be aware that the fallback is why this
  mistake survives so long before it bites.
- **An INTEGER 0 counts as "present" when you compare it against `''`** — the sibling of the
  double-quote trap above, and from the same cause: SQLite answers a different question cleanly.
  `display_publish_time` is `typeof='integer'` on all 116,281 undated rows and is integer **0** on
  104,776 of them, so `COALESCE(display_publish_time,'') != ''` is **TRUE** for every one of them —
  integers sort before text in SQLite's type ordering. SQL therefore reported 116,281 rows as
  having a recoverable date where Python, in which `0` is falsy, reported **106,732**. Python was
  right. **Compare against the type you expect** (`display_publish_time > 0`), never against `''`,
  and be suspicious whenever a "presence" count comes out suspiciously complete.
  (`docs/working/undated-citation-weight.md` §5.)
- **An unordered `LIMIT` is not a sample.** `... WHERE date_written>0 LIMIT 4000` with no
  `ORDER BY` returns the first 4,000 rows in rowid order, which on this corpus means the low-id
  sites. A date-agreement check run that way reported **68.8%** agreement between `date_written`
  and `date_published` and read as "date_published is unreliable"; over the full 229,208 pairs the
  agreement is **83.1% exact / 92.7% within ±7 days**. The slice was dominated by `gd`, which runs
  at median −3 days with only 46% within ±1. A sampling problem had been diagnosed as a data
  problem. Use `ORDER BY RANDOM() LIMIT n`, or aggregate the whole population — and note this is
  the same lesson as the fixed-site panel (`scripts/rnd/analysis/panel.py`,
  `rmb-coverage.md` §4 trap 3): **the slice you get for free is never the slice you want.**
- **Partial index gotcha**: `idx_documents_url` is defined as `WHERE url != ''`. SQLite will NOT use this index for queries that omit that predicate. Always include `AND url != ''` in WHERE clauses that filter by URL, or expect a full table scan.

## Adding a New gkmlpt Site

gkmlpt is Guangdong-only. Just add to the `SITES` dict in `crawlers/gkmlpt.py`:
```python
"newcity": {
    "name": "City Name",
    "base_url": "http://www.example.gov.cn",
    "admin_level": "municipal",  # or "district", "department"
},
```
Then: `python3 -m crawlers.gkmlpt --site newcity`

## Adding a New Ministry/Province

Requires a new crawler module. See `crawlers/mof.py` or `crawlers/mee.py` as templates,
or add a site to the generic `crawlers/govcms.py` registry when its CMS matches a known dialect.

## Open Questions / Unknowns

> **Practice:** whenever a question comes up that we can't answer from the code
> or current knowledge, log it here (with the date and what we *do* know). When
> it gets resolved, move the answer into the relevant section above and delete
> the entry. This is the project's running "things we're unsure about" list.

- **(mostly RESOLVED 2026-07) Droplet reachability of `gd`/`huizhou`/`yangjiang`.**
  `gd.gov.cn` IS reachable from the NYC droplet (HTTP 200) and is already covered
  by nightly `gkmlpt --sync` (which iterates ALL `SITES`, applying the browser UA
  for `gd`). **`huizhou` + `yangjiang` are hard-blocked from the droplet's
  DigitalOcean IP** (connection refused / blackholed, even with browser UA +
  https) — classic "CN gov site blocks datacenter IPs, allows residential." Only
  a residential IP could reach them. The Mac's nightly cron was BROKEN anyway
  (relative-path bug → hadn't run since ~May 26) and is being removed, so the
  `IS_MAC` block in `daily_sync.sh` is now effectively dead. **DECISION NEEDED:**
  accept the huizhou/yangjiang gap, crawl them occasionally from a residential IP,
  or proxy. (See `docs/working/todos.md` §1a.)
- **(RESOLVED 2026-07) Citations rebuilt nightly** — `extract_citations.py` is now
  wired into `daily_sync.sh` Phase 2b (after classification), so `/chain`, the
  network, "cited by", and `citation_rank` stay current. Pure CPU, ~$0.
- **(RESOLVED 2026-07-14) Citation rebuild sped up ~49× via an indexed resolver.**
  `extract_citations.py`'s named/LLM resolution WAS O(docs × titles) — each `《》`/LLM
  ref substring-scanned ALL ~200k titles — so at ~208k docs a full rebuild took **4.4h**
  and silently blew past the Phase 2b timeout, leaving `citations`/`citation_rank`
  stale. Fixed with `TitleMatcher` (n-gram inverted index + substring-gen): a rebuild
  now runs in **~5.4 min** with **byte-identical resolved counts** (validated on the
  live corpus: formal 24,327 / named 86,830 / llm 44,896). Phase 2b timeout left at
  10800s as generous headroom. Parity-tested (0 mismatches / 6k synthetic queries).
  **(2026-08-10 recall upgrade — see coverage-tracker §14)** the matcher now
  NORMALIZES titles + 文号 (folds `《》`/brackets/whitespace, strips `中华人民共和国`)
  on both sides, so the resolved counts intentionally went UP (named→114,966,
  llm→66,423, formal→29,545; docs-with-inbound ~12,102→35,880) — the old
  "byte-identical" baseline no longer applies.
  **(2026-08-22 round-2 + DIAGNOSIS)** Citation resolution sits at a **~51%
  ceiling that is COVERAGE-bound, not matching-bound.** A full audit of the ~219k
  unresolved edges found re-running the resolver on them resolves **0** — the
  overwhelming majority are genuine coverage gaps (the cited doc isn't in the
  corpus: other-city municipal docs, 1990s–2000s historical docs, never-crawled
  central docs, foreign laws, and non-document refs like "中央经济工作会议").
  Resolution can't exceed ~52–54% by matching alone; **it only rises by ingesting
  the cited documents** — i.e. the unresolved refs are a prioritized crawl shopping
  list (ties into the coverage campaign). A conservative round-2 matcher fix
  (`_agg_docnum`/`_core_docnum` 文号 folding + `resolve_ref` 《》 title-core
  fallback, length-gated ≥10, zero-regression) recovers the fixable minority:
  **+2,803 edges → 51.5%**. Applied by nightly Phase 2b.
  **(2026-10-01 proxy-target fix.)** The resolver was crediting citations of a national law
  to whichever corpus doc EMBEDS the law's name (河南省实施《城乡规划法》办法 held 2,139
  inbound + the corpus-max `citation_rank`; the law itself held 0) because `TitleMatcher`
  gated its exact tier on `len(ref) >= 8` and short law names (城乡规划法 = 5 chars) never
  got an exact chance. Fix (commits `cd42903`, `c979a82`): exact normalized-title / title-
  core matches win before any containment; mirror tie-break by level then id; 1-tuple caller
  compat. `tests/test_citation_proxy_fix.py` (6 cases). Resolved edges 279,409 → **287,607**
  (+8,198, no loss); top-30 by `citation_rank` is now framework laws. Earlier "byte-identical
  resolved counts" baselines are superseded. NOTE: ~2% of unresolved
  named refs are **character-scrambled inside `body_text_cn`** (anti-scraping
  artifact) — unrecoverable without re-extracting those bodies.
- **(RESOLVED 2026-10-07) Crawler timeouts / why Phase 1 takes four hours.** Measured
  per-crawler over 11 nightlies in `docs/working/nightly-phase1-timing.md`. The 2026-07
  guess above was wrong on the list: only **4** crawlers hit the 1800s cap, not 11, and 7
  of the 11 it named now finish in under 70s. The real shape: Phase 1 runs **240-271 min
  to add ~250 documents**, and **15 crawlers whose MEDIAN new-doc yield is zero account for
  196 of the 252 median minutes**. Worst: `zhejiang` 1800s capped 7/11 nights for ZERO rows
  in 11 nights (nothing paginates from a US IP); `govcms --group dept` capped 11/11 while
  reaching only 160 of 232 sites; `beijing` capped 11/11, killed at 2,640/6,821 items, 17
  new docs in 10 nights; `gkmlpt --sync` capped 11/11, reaching 4 of 63 sites; `jiangsu`
  1276s walking 262 pages for 3 new docs. Phase 1 is purely network-bound (load average
  0.17 on 2 vCPU). Compounding it, these crawlers skip only on "already stored WITH a
  body", so 1,628 `bj` + 5,388 `miit` + 1,022 `suzhou` rows are re-fetched every night
  forever (miit's are anti-bot stubs that can never gain a body from NYC).
  **Shipped (`36fba8a`):** `run_crawler_t <seconds>` per-crawler caps (`run_crawler` is
  that with the 1800s default), `run_weekly <dow>` for the zero-yield walkers one weekday
  each (sic, ipc_court, chongqing, wuhan, most, hangzhou), and `zhejiang` off the nightly
  path to a Monday probe under a 600s cap. Central ministries (gov/ndrc/mof/mee/cac/miit)
  deliberately stay NIGHTLY: the product is a daily tracker, so their cost belongs to an
  early-exit fix, not to cadence. **Still open** (each needs its named verification first):
  skip-on-presence for `beijing`, the `gkmlpt` per-site diff scope, a `jiangsu` early exit
  gated on confirming listing pages are reverse-chronological, dept-group rotation in 3
  chunks (which would *increase* coverage), and 2-wide parallelism (bounded by the
  2-writer SQLite rule). Together those would take Phase 1 to roughly 100 min.
- **(ANSWERED 2026-10-09, and it is a different population than the question assumed.) The
  short-bodied documents are overwhelmingly ATTACHMENT-ONLY, not extraction failures — and
  ~6,013 of them are reachable right now over plain `http://`.** Chasing the trim question below
  found that **7,802** documents have a body under 400 chars saying 详见附件 / 文件下载链接, of which
  **6,731 (86%) carry `attachments_json`** and **6,013 name a PDF**, across 45 sites (szdp 958,
  szlhq 563, szeb 438, hrss 428, jtys 412, swj 313). **Zero** have been enriched. These are not
  bodies that failed to extract; the content is in a PDF, so the tool is `extract_pdf_text.py`
  and neither the trim nor HTML re-extraction.
  - **Two blockers, both avoidable.** (a) `extract_pdf_text.py` finds the attachment URL by
    PARSING SAVED RAW HTML, and the raw-HTML mirror begins **2026-06-08** (see the Open Question
    below), so it cannot see the URL for most of these — but **`attachments_json` already holds
    the url**, with `name`, `mime` and `size`. (b) Fetching over the stored `https://` URL fails
    on **5 of 6** sampled sites with `SSL: BAD_ECPOINT`, an OpenSSL elliptic-curve parse error —
    these hosts serve certificates OpenSSL cannot handle (very likely SM2, the Chinese national
    standard). **Not a firewall and not a WAF.**
  - **The fix is one line of protocol.** Forcing `http://` succeeded on **8 of 8** probes with
    valid `%PDF-` magic, including all 6 that failed over https. This GENERALIZES what CLAUDE.md
    already recorded as a `sz_gazette` parenthetical — "byte-checked; http only, https fails from
    Python" — from one crawler's quirk to a property of Shenzhen government hosts. Any crawler or
    tool hitting `*.sz.gov.cn` and its bureau subdomains should try `http://` before concluding a
    host is unreachable.
  - **SHIPPED and verified 2026-10-10 (`31f7475`).** All three parts are now in place: the
    `attachments_json` url, the `https` → `http` retry, and — the piece that was still missing —
    the **candidate gates**, which excluded the very rows the other two fixes were for. Two gates,
    each costing a measured population: the MARKER gate (body must say 附件 / 点击 / 下载) hid
    **1,100** rows whose body carries none of them because the body IS the attachment's filename
    (hrss 238, jieyang 175, zhuhai 112, jiangmen 84); and `raw_html_path != ''` cost **~511** more,
    although `attachment_url_from_json` needs no HTML and that column is a dangling pointer for all
    725 mofcom rows. The predicate is now `candidate_where(body_threshold, site)`, exercised as real
    SQL against fixture rows in `tests/test_pdf_candidate_gate.py` (9 cases).
  - **End-to-end result on a named target**, `--site jieyang`: **24 processed, 23 PDFs with text,
    1 scanned (no text layer), 0 download errors, 0 skipped for "no HTML or no attachment URL"** —
    and every one of those rows had `html=N`, so the old gate could not see them at all. Document
    `207337` 揭阳市2016年市本级决算草案报告 went **87 → 14,352 characters** of the 财政局局长's
    final-accounts report to the municipal 人大; `208476` → 23,069; `211697` → 5,530. The one
    failure, `204269`, is the scanned PDF. So the yield is real primary fiscal text
    (部门预算 / 部门决算 / 预算执行情况), not boilerplate.
  - **The corpus-wide drain is STILL TO DO, and the first attempt taught the economics.** A bounded
    `--limit 800` run enriched **160** documents in 57 minutes and then wrote nothing for 32. It was
    not stuck: 43 s of CPU, a frozen WAL and an ESTABLISHED socket whose fd timestamp kept advancing
    showed it CYCLING through unresponsive hosts. `HostBreaker`'s logic was fine; the cost per trip
    was not — `download_attachment` tried https then http at 30 s each, so a dead row cost 60 s and
    retiring one host took `HOST_FAIL_LIMIT` x 60 s = **eight minutes**. Fixed in `2653392` without a
    tuned constant: the http fallback exists ONLY for the SM2 `BAD_ECPOINT` failure above, and a
    timeout is not a TLS failure, so `_is_timeout(exc)` now gates the retry and halves every
    dead-host cost. `--fetch-timeout` was added for the same reason (default 30; use **~10** for a
    bulk pass — a healthy host answered in ~1.9 s over 24 documents).
  - **Sizing for whoever runs it:** the DEFAULT `--max-body-len` finds **3,364** candidates where a
    400-char threshold finds **16,882**, so `--max-body-len 400` is the fuller sweep and jieyang
    alone still has 568 rows under 400 chars. Run it in bounded `--limit` chunks that end before
    06:00 UTC (the 2-writer rule), with `--fetch-timeout 10`, and read progress from the DATABASE
    (candidate rows leaving the work set) rather than the log unless you pass `python3 -u`.
- **(RESOLVED 2026-10-10) `trim_body_tails.py` has RUN, and its pre-registered prediction was a
  hit.** `--apply` changed **32,934 bodies** (663 flagged, 0 skipped because the body changed since
  the scan, 0 lock retries); reversible via `--revert`, audit in `body_tail_trims`. The question was
  whether to write `body_fetch_failures` rows for the content-free residue, and the registered
  prediction was ~163 rows measured **functionally** (nothing left after removing the title AND the
  metadata boilerplate — never a length cutoff, because the content-free set spanned 26-158 chars
  while any cutoff capturing it also caught 758 rows that do have content). **Measured: 135.** So
  the rule it carried ("~150 → wire it, a 20-line change") resolves to *worth wiring*.
  **The first telling of that measurement was wrong, and it is the aggregate-vs-named trap again.**
  A whole-corpus scan finds **3,789** content-free rows under 200 chars, which against a prediction
  of 163 reads as 23x off. Wrong denominator: joined against `body_tail_trims.doc_id`, **3,654 of
  the 3,789 were already under 200 characters before the trim**, so only 135 belong to the
  prediction's population. **Compute a prediction's own denominator, not the convenient one.**
  **The residue is mostly the population the entry above already identified**, and bigger than that
  entry's framing implied: of the 3,654 pre-existing rows, **3,520 are `title_only`** (the body is
  the title and nothing else) and **251 are attachment stubs** (`2014年度汕尾市人民政府办公室部门决算.pdf`),
  concentrated in hrss 980, bjd_xicheng 239, mzj 235, pbc 223, szlhq 170. All count as "has a body",
  so `backfill_from_html.py` and the nightly skip them forever. The `extract_pdf_text.py` work above
  (prefer `attachments_json`'s url, retry https → http) is the fix for the attachment share; the
  3,520 title-only rows are a separate and larger question, and whether to fix them per-site at the
  extractor (as `pbc` was) or once centrally is now the open part.
  **Two smaller findings from the same run.** (a) **18** rows still carry a tail marker after the
  trim, all shaped `<title>.pdf相关解读` on a single line — a gap in the inline rule. (b) The
  staleness bookkeeping works: exactly **32,934** `doc_search_seg_state` rows now mismatch on
  `body_len`, so Phase 2c re-segments precisely the changed bodies. Had that been 0, the trim would
  have been invisible to relevance search.
  **Pre-registered and still pending** (`docs/working/prereg-next-rebuild.md`): **276 named citation
  edges** whose `target_ref` survives only in a removed tail (167 resolved) must be absent after the
  next Phase 2b rebuild — including two *reciprocal* pairs (3504171↔3504176, 3950035↔3950045) and a
  **self-citation** (4644962→4644962), which are the signature of a 相关链接 widget read as
  references. The net resolved count is explicitly NOT predicted, because the classifier drain adds
  `llm` edges in the same window.
- **(2026-10-08) Why do 55% of newly-authorized cities' regulations fall outside the three
  domains the 2015 立法法 amendment confined them to?** `local-legislative-devolution.md` measures
  the confinement as real but leaky: the 283 cities that gained legislative power in 2015-17 do
  legislate inside 城乡建设与管理 / 环境保护 / 历史文化保护 9-16 pt more than the 79 incumbents in
  the same period, yet most of their output still scores outside it. Three candidate explanations
  and we cannot separate them: genuine scope creep that provincial 人大 review tolerates; titles
  that understate a regulation whose substance IS in scope; or the keyword proxy missing permitted
  material. **What would settle it:** the bodies. The `npc` tier is metadata-only (0 of 31,070
  rows carry text, "Body requires Chinese IP access"), so this specific question is gated on the
  same residential/HK vantage as the MIIT stubs. A cheaper partial route: the 备案 (filing-for-
  review) records, if any source publishes which municipal regulations were returned or amended
  on review.
- **(2026-11-05; MOSTLY RESOLVED 2026-11-25 — `politics`, `finance`, `info` and `legal` are
  now paginated channel datasources in `crawlers/xinhua.py`, see the commands section. Still
  open: `/world/`, `/local/`, `/money/` and `/comments/` have datasources too and are not
  configured, and the bare-path items remain homepage-only.) The first diagnosis of this was
  WRONG — kept here because the correction is the useful part. The Xinhua tier is a DAILY
  SAMPLE of Xinhua, not Xinhua.** `www.news.cn`
  contributed **0 of 6** brief URLs while the corpus held 6,080 documents from that host,
  including a missing **二十届五中全会公报** (4,728 CJK). I first recorded that as "missing a whole
  path family". It is not: grouping every held `xinhua` URL into shapes shows all six shapes are
  already present — `/tech/<YMD>/<HEX>/c.html` **2,246**, bare `/<YMD>/<HEX>/c.html` **5,785**,
  `/politics/<YMD>/<HEX>/c.html` **249**. The crawler reaches those paths and is current (newest
  non-ingested row 2026-11-04, 10-39 rows/day without a gap).
  - **The actual mechanism is the DISCOVERY SURFACE.** `SECTIONS` has five entries: `tech` and
    `fortune` (JSON datasources, so paginated and complete), `politics/zywj` twice (central
    documents), and `general` — which is a **scrape of the xinhuanet.com homepage**. Every one of
    those 5,785 bare-path documents comes from that homepage scrape, and a homepage has no
    pagination and no archive: anything that scrolls off between nightly runs is lost
    **permanently**. Xinhua publishes hundreds of items a day and we capture 10-39.
  - **Two channels have no section entry at all.** `/politics/` — the main politics channel,
    distinct from `politics/zywj` — holds 249 documents, all incidental homepage catches, and
    `/info/` holds **1** (the row this ingest added). The 五中全会公报 sat in `/politics/`.
  - **Consequence for the research, which is why this is not cosmetic:** any Xinhua-denominated
    attention or share measure is computed over a homepage sample whose selection is *Xinhua's own
    front-page editorial choice at ~06:00 UTC*, not over Xinhua's output. That is a defensible
    instrument for "what the agency foregrounded" and NOT one for "what the agency published", and
    nothing currently records which of the two a given memo assumed.
  - **Fix, in cost order:** add `/politics/` and `/info/` as JSON datasources the way `tech` and
    `fortune` already work (their `ds_<id>.json` ids are discoverable from each channel's page),
    which converts the biggest channels from snapshot to paginated. Leave `general` as a
    supplement rather than the backbone.
- **(2026-11-05) 《智能体发展自律公约》 is still 0 titles.** The corpus holds only coverage
  (`guancha` 900206803, `yicai`), because its publisher CAICT (`caict.ac.cn`) returns **412**
  from the droplet. Same for the full 18-point text of 《携手构建全球开放人工智能行动倡议》:
  the WIC page we now hold is the committee's *announcement*, which describes the 18 items
  across four themes without enumerating them. Both need a non-datacenter vantage or a mirror
  on a reachable host — the same residential/HK question as the MIIT stubs and the npc bodies.
- **(2026-10-08) Three stale watcher chains are sleeping on the droplet** (pids 244667/244669,
  3259309, 3772407), each stuck on the self-matching `pgrep` described above. They consume nothing
  but a 15-30s sleep, and one is holding an unexecuted `build_site_stats.py`, so `site_stats` /
  `corpus_stats` are stale as of the Wuxi merge (cosmetic: the homepage's cached counts). NOT
  killed — the standing rule is to ask first. Either kill them and run `build_site_stats.py` once
  the write lock clears, or let the next nightly's Phase 2c rebuild those tables anyway, which it
  will.
- **(2026-10-09) Why does `raw_html_path` point at files that were never written, and how many
  rows are affected?** All 725 mojibake `mofcom` rows carry `raw_html_path` values like
  `raw_html/mofcom/2278.html`, while `raw_html/mofcom/` contains **223** files all named by DB id
  (`12701950.html`). So the path was recorded from the crawler's pre-`store_document` local id
  rather than the final row id, or the files were written and later lost. Consequence: any tool
  that re-parses saved HTML (`backfill_from_html.py`, `redate_from_html.py`,
  `trim_body_tails.py --apply` with re-extraction) silently finds nothing for these rows and falls
  through, and the mojibake repair had to re-fetch over the network instead. **What we know:** the
  dangling pointers are confirmed for `mofcom`'s export-control section; whether other crawlers
  share the pattern is **unmeasured**. A cheap check is a sampled `os.path.exists` over
  `raw_html_path` grouped by `site_key` — worth running before anyone relies on the raw-HTML
  mirror again.
- **(2026-11-12) Two more chrome/title defects, found by the media-bias replication.** (a)
  `latepost`: 207 of 408 bodies carry a sidebar of OTHER outlets' headlines that
  `discourse_vocab.strip_chrome` does not cut (it handles guancha only); all 8 sampled latepost
  corruption hits came from it. **FIXED 2026-12-22:** the sidebar is NetEase page chrome inside
  the `post_body` container (post_statement div + 阅读下一篇 rail + comment script); all 476
  bodies held it (673,386 chars). `crawlers/latepost.py` now stops at
  `<div class="post_statement`, and `scripts/rnd/backfill/repair_latepost_bodies.py` cuts the
  stored rows (audit `latepost_body_repairs`, reversible) — see
  `docs/working/latepost-chrome-repair.md`. (b) The `mem` crawler truncates titles at ~25 characters, so two
  distinct ministry notices can share a title and collapse under title dedup. Unmeasured: how many
  other sites carry sidebar chrome; a per-site check of repeated non-article lines would find them.
- **(2026-11-12) Central news hosted on a city portal is levelled as the city.** `jcgov`
  (晋城) carries 814 rows in `/dtxx/gnyw/` (国内要闻) and `/dtxx/gwyyw/` (国务院要闻), all
  `admin_level_doc='municipal'`: Xi speeches, 中央纪委 notices, State Council readouts. The
  province fix's hand-check found every one of its post-fix errors here (55/60 correct overall),
  so the defect is the LEVEL layer, not province. Unmeasured: how many other city portals carry
  a national-news section. A section-path rule or a 新华社/来源 cue would catch most.
- **(2026-11-12) `suzhou_ah` crawls 苏州 (Jiangsu), not 宿州 (Anhui).** Its host is
  www.suzhou.gov.cn, the same as `suzhou`; the real 宿州 site is `ahsz`. Overridden to `js` in
  `_PROV_EXACT` and `site_selection_gdp.py`; `docs/working/china-admin-coverage.csv` and
  `gov-website-catalogue.csv` still say 宿州. Unmeasured: duplicate rows between the two keys.
- **(2026-11-12) Guancha multi-page articles are stored as page 1 only.** Found while
  building the disputes: 900200671, 900090984, 12725981, 900175926 and 900065595 hold page 1 of
  2+ (the 王旭东 piece's own title sentence is on page 2). Unmeasured: how many guancha rows are
  truncated this way, and whether the crawler can follow the pager. Matters because commentary is
  where the argued register lives.
- **(2026-06) Is DeepSeek `references_json` worth the cost over regex refs?**
  We have regex-extracted `references_source` on ~133k docs (`regex_v1`). A
  sample comparison found ~72% overlap with DeepSeek's refs. Open question
  whether the DeepSeek pass adds enough citation quality to justify classifying
  the long tail for references specifically (vs. other classification fields).

## Known Issues

- **(2026-08-11) Bot/scraper overload can hang the site ("loads forever").** The app
  runs `uvicorn --workers 2` on a 2-vCPU box. A scraper walking `/raw_html/` (the
  ~252k-page raw-HTML mirror) sequentially by id — plus a `57.141.20.0/24` cluster
  spreading requests across the subnet to dodge per-IP limits — saturated both workers,
  so real requests (e.g. a `/browse?site=X` click) queued and timed out. The DB/queries
  are fine (site filter is 0.02s via `idx_documents_site`); it's pure serving capacity.
  **Mitigations in place:** nginx per-IP rate limiting (`/etc/nginx/conf.d/ratelimit.conf`
  — `perip` 10r/s, `rawhtml` 2r/s, a `harvester` geo-zone throttling known bulk
  sources to 1r/s; 429 on exceed) wired into `location /` and `location /raw_html/`;
  `robots.txt` disallows `/raw_html`, `/cms_files`, `/api`. To lift/adjust a throttle,
  edit `ratelimit.conf` (the `geo $harvester` list) + `nginx -t && systemctl reload nginx`.
  GOTCHA: nginx (`www-data`) can't traverse into `/root`, so anything it serves by
  `alias` from `/root/china-governance/...` returns **403** — `robots.txt` is therefore
  served from `/var/www/robots.txt` (a copy; re-copy from `web/static/robots.txt` after
  editing). The same 403 affects the `location /static/` alias (pre-existing; assets
  come from CDN so it doesn't break rendering). Right after an app restart the 1h query
  cache is COLD, so the first hit to heavy endpoints (/network, /officials, the sites
  aggregate) is slow and — under bot load — can block a worker until warm; this looks
  like a hang but self-resolves. If it recurs hard, consider `--workers 3`.
- **(2026-09-28 — MEASURED root cause of "loads forever", supersedes the bot framing
  above for the current site.)** Two independent profiles (`docs/working/perf-diagnosis.md`,
  `perf-endpoint-baseline.md`, `perf-query-profile.md`) found the "loads forever" is NOT
  bot load (Basic Auth now bounces bots: ~2,500 × 401/day, ~0 reach the app). It is
  `get_sites` (`web/services/documents.py:366`): `sites LEFT JOIN documents GROUP BY
  site_key` with `SUM(CASE WHEN body_text_cn != '')` makes SQLite build an AUTOMATIC
  COVERING INDEX pulling `body_text_cn` for all 313k rows (~4GB overflow through the 32MB
  cache), so `/` is **~72s cold / ~30ms warm** and does NOT warm up. The 1h cache is
  **per-worker on 2 workers**, so it recomputes per worker per hour and starves the site to
  one worker while it runs. FIX = precompute a `site_stats` table nightly (an index can't
  help; the aggregate must read the body column). **(Clarified 2026-10-08 — the wording above
  misled me into nearly abandoning a feature.) The 74 seconds was the AUTOMATIC COVERING INDEX,
  not the body read.** Verified with `EXPLAIN QUERY PLAN`: the `sites LEFT JOIN documents GROUP BY
  site_key` shape plans as `SEARCH d USING AUTOMATIC COVERING INDEX (site_key=?) LEFT-JOIN`,
  materializing ~4GB through a 32MB cache. A *plain sequential* read of every body is **7.3s for
  all 346,955 rows** (2.2s for the `!= ''` predicate, which the engine answers from each record's
  length header) and plans as a bare `SCAN documents`. So per-document body-derived columns ARE
  affordable — `doc_len(doc_id, chars)` is built inside `build_site_stats`'s existing single scan
  for ~5s — **provided the aggregation stays in Python and no SQL-side `GROUP BY` touches the
  body.** `tests/test_tracker_intensity.py` asserts that query plan, so an edit that reintroduces
  the materialization fails loudly. Also: `classify_main_name` has NO index
  (`idx_documents_category` is on `category_id`, a look-alike trap), so the categories facet
  + category browse filter full-scan (1.3-5.7s); `CREATE INDEX idx_documents_classify_main
  ON documents(classify_main_name)` fixes both. Everything else (<250ms) is healthy. See
  the fix plan in `perf-diagnosis.md`. **All three fixes shipped:** `site_stats` (74s → 2.3s),
  the index, and `corpus_stats` (commit `ebf1dc8`, same single scan in `build_site_stats.py`,
  read by `get_stats` with a live-query fallback) → `/` cold **0.23s**, `/browse` **0.35s**.
  Both tables rebuild nightly in Phase 2c, alongside **`doc_len(doc_id, chars)`** — per-document
  `LENGTH(body_text_cn)` from the same single scan, so later analysis reads a body length as an int
  instead of re-reading the body (used by `tracker_weekly`'s intensity columns).
- **(2026-08-11) The public site is PRIVATE — behind HTTP Basic Auth.** nginx
  server-level `auth_basic` on the chinagovernance :443 block; creds in
  `/etc/nginx/.htpasswd` (user `admin`, apr1 hash — NOT in the repo). This supersedes
  the bot mitigations above (moot while private, kept as defense-in-depth).
  `/.well-known/acme-challenge/` is exempted so certbot renewals still work.
  `daily_sync` is unaffected (its checks curl `localhost:8001`, bypassing nginx; only
  the Telegram report's `/document/` hyperlinks now require the login). Manage:
  - Change/add a user: `htpasswd -B /etc/nginx/.htpasswd <user>` (apache2-utils) or
    `H=$(openssl passwd -apr1); echo "user:$H" >> /etc/nginx/.htpasswd`; then
    `nginx -t && systemctl reload nginx`.
  - Make PUBLIC again: comment out the two `auth_basic` lines in
    `/etc/nginx/sites-enabled/chinagovernance`, then `nginx -t && systemctl reload nginx`.


- **(2026-10-09) A field can be destroyed AT THE SOURCE while its siblings are fine — and
  a mojibake title removes a document from every title-keyed analysis.** 725 `mofcom`
  export-control rows were stored with every CJK character in the TITLE replaced by a literal
  ASCII `?` (`0x3f` — **not** U+FFFD, which is what our own `errors="replace"` produces at
  `crawlers/mofcom.py:403/608` and `base.py:718`, so our decoding was never the cause). The
  **article page is clean**, which is why 724 of the 725 BODIES are intact and none are mojibake;
  it is the export-control **listing endpoint** that serves the field that way. Consequence, which
  is the part that matters: a mojibake title is invisible to BOTH FTS indexes, can never be a
  citation target, and can never match a `title_reissue` diffusion edge — so the ministry holding
  **500 of the 1,071 出口管制 documents** had 725 documents absent from every title-keyed count.
  **A corpus can hold a document and still not have it.**
  - **Root fix shipped** (`4ad3670`): `crawlers/mofcom.py:_best_ec_title()` prefers the ARTICLE
    page's `var title` (which `_extract_ec_meta` already parsed for `source`/`publishTime`) and
    falls back to the listing only when the page gives nothing. It also initialises `meta = {}`
    per row — `meta` previously persisted across loop iterations, which was harmless only while
    nothing outside the `try` read it.
  - **Repair for rows stored earlier**: `scripts/rnd/backfill/repair_mofcom_titles.py` re-fetches
    the article (703 of 725 recovered, 0 fetch failures), then `--body-fallback` sets the title
    from the body's own `【发布文号】` for rows whose page is now the **portal shell** because the
    article was DELISTED (13 more). **9 rows remain mojibake on purpose** — no header, and a
    fabricated title is worse than a visibly broken one. `raw_html_path` is a DANGLING pointer on
    all 725 (it names `raw_html/mofcom/2278.html` while that directory stores files by doc id), so
    disk re-parsing was impossible; see the Open Question below.
  - **Do not over-read the delisting.** I first called these instruments the portal had removed and
    we alone retained; measured, that is **too strong** — we already hold the same instruments
    under full descriptive titles from another crawl path, with exact 文号 agreement
    (商务部公告2025年第1号/第18号/第21号/第22号, 不可靠实体清单工作机制公告〔2025〕7号/〔2025〕8号).
    What the recovery bought is searchability and 文号 linkage to the twin, not rescue.
- **(2026-11-05) THE SAME FAILURE CLASS BY A DIFFERENT ROUTE, and this time our decoding WAS
  the cause.** `base._decode` hardcoded `raw.decode("utf-8", errors="replace")` and never
  consulted the page's declared charset, so **every GBK/GB18030-served page became U+FFFD
  mojibake**. Measured on `hn.chinanews.com.cn`: 2,538 characters of which **10** were CJK,
  title included. The entry above was careful to clear our decoding for mofcom (that
  corruption is an ASCII `?` served by the listing endpoint) — which is exactly why this one
  survived so long. **Two different causes, one consequence**, and the consequence is the
  sentence above: a mojibake title is invisible to BOTH FTS indexes, can never be a citation
  target, can never match a `title_reissue` edge.
  - **Fixed** in `_decode_text`, and deliberately conservative because all 48 crawlers share
    it: utf-8 is tried **first** and its result kept unless replacement characters exceed a
    stray-byte rate (`max(8, len//2000)`); only then is the declared charset, then gb18030,
    then big5 consulted, and an alternative is accepted **only if it strictly reduces** the
    replacement count. `tests/test_finmedia_extract.py` pins the safety property directly —
    *a page that decoded cleanly before decodes identically now* — plus a stray-bad-byte case
    that must NOT trigger a re-decode.
  - **Live proof**: `decoded as gb2312 (3133 → 0 bad chars)` recovered
    湖南省网信办集中约谈某文化传媒公司等4家大模型运营单位 — a 网信办 **约谈** of four
    large-model operators over 算法备案 and 数据安全 failures, i.e. precisely the enforcement
    layer no government portal publishes. Note 约谈 is 2 characters AND not a jieba token, so
    it sits in the both-indexes blind spot documented above and is findable only by `LIKE`.
  - **Swept the same day, and the back-catalogue damage is SMALL.** The fix only helps rows
    crawled from now on, so: **38 documents have a U+FFFD in the TITLE** (`yueyang` 32, `36kr` 4,
    `people` 2) and **572 have a body that is >= 5% replacement characters** (`people` 540,
    `yueyang` 30, `hunan` 2), out of 377,945. `yueyang` (岳阳, a Hunan prefecture city) is the
    one site whose titles are wholly destroyed — `ȫ���ܶ���Ⱦ�������ι���ר����Ȼ��ٿ�` — and it
    is GBK-served, so a re-crawl now repairs all 32 titles and 30 bodies. `people`'s 540 are
    PARTIAL (2 titles affected, so most bodies carry a few bad characters in otherwise sound
    text) and need a per-row look before any repair; `36kr`'s are single words mid-sentence
    (`大产品���位`). **Do not read 572 as 572 lost documents** — only the 38 title cases are
    title-keyed-invisible, which is the consequence that actually matters.
- **(2026-11-06) A THIRD route to the same consequence, and the biggest: 42,942 citations
  resolve to a target with NO BODY while a full-text copy of the same instrument is held.**
  Full write-up: `docs/working/citation-target-has-no-text.md`. Two defects, found by ordering
  ONE document's six cited authorities by citation count.
  - **The small one: a zero-width space makes a title unmatchable.** `12694197` is titled
    `'\u200b中华人民共和国网络安全法'`. U+200B defeats **two** steps of `_norm_title` — `\s` does
    not match it (`'\u200b'.isspace()` is `False`; U+200B is category `Cf`), and because the
    string then no longer *starts with* 中华人民共和国 the PRC-prefix strip is skipped too. So
    the 11,047-char statute normalizes to `'\u200b中华人民共和国网络安全法'` while the 2,256-char
    新华社 wire copy normalizes to `'网络安全法'`, takes the exact match, and holds all **696**
    citers. Measured: **559** of 381,983 titles carry an invisible character (U+200B 523,
    U+200C 32, U+200D 6, U+00AD 1; `bj` 133, `stdaily` 79, `cac` 58, `guancha` 52), **73**
    law-shaped. Folding them would make only **29** documents competing candidates.
  - **The large one: the tie-break has no notion of having a text.** `TitleMatcher`'s mirror
    selection is `(genre_rank, level_rank, id)` with **no body term**. The `npc` tier is
    metadata-only (0 of 31,070 rows carry text) and is `central`, so npc systematically wins
    the representative slot for national statutes. **719** normalized titles have a cited copy
    with 0 body while a ≥1,000-char sibling is held, carrying **42,942** citations: 道路交通安全法
    2,290 (full text on `gdyjt`, 15,969ch), 行政处罚法 1,138, 安全生产法 953, 行政许可法 800,
    食品安全法 631, **民法典 470 while `mzj` holds 219,440 chars of it**.
  - **State the consequence precisely — this is NOT a graph defect.** The edge exists and
    pointing a 民法典 reference at the npc record of 民法典 is arguably the right IDENTITY
    choice. What is broken is that the representative carrying that identity has no text while
    a text-bearing copy of the same instrument sits in the corpus. Analyses that only COUNT
    edges are unaffected; anything that follows an edge to the target's TEXT (content
    co-citation, citer/cited similarity, "what does the cited provision say", any stem or
    fidelity measure against the target body) gets an empty string for ~43k edges, and nothing
    records which kind a given memo is.
  - **NEITHER IS FIXED, on purpose.** The zero-width fold is correct in principle but its only
    material effect is to redirect 696 citations onto a different **edition** (the 2025-12-29
    amended 网络安全法), and which edition a 2017 citation should point at is a research decision.
    The tie-break fix is a ~43k-edge change to the core analytical layer. Preferred direction is
    to keep the identity and resolve TEXT through `doc_identity.instrument_id` the way
    `instrument_inbound` already does — a read-path change in analysis code that cannot move an
    edge. Decision pending.
  - **Method, and it is the transferable part:** this was found by **ordering a six-row table by
    citation count**, not by an audit and not by any aggregate. The 2026-10-01 proxy-target bug
    surfaced the same way. Both are arguments for building more single-document views; the
    dossier that produced this one is `docs/working/public-single-page.md`.
- **Broken/unreliable gkmlpt sites** (Dongguan, Foshan, Bao'an, Shantou, Zhaoqing,
  Zhanjiang, Chaozhou, Yantian, gd-partial): the authoritative list with per-site
  reasons now lives in code — `crawlers/gkmlpt.py` → `KNOWN_BROKEN`. A bulk
  `--sync` still attempts them and they simply fail; a manual `--site X` can retry
  one if it recovers. (Meizhou/Maoming/Qingyuan were removed from the SITES dict.)
- **Per-crawler quirks** (MIIT/MOST/SAMR US-timeouts, CAC zcfg 404, CLT WP 502,
  etc.) now live in each crawler's docstring, not here — grep the crawler file.
- **`daily_sync.sh` report says `rsync: true` on the droplet even though NO rsync
  happens.** Marker-gated Phase 3 publishes in place (WAL checkpoint + restart);
  the `RSYNC_OK` variable is just a mislabeled "publish succeeded" flag. Cosmetic
  — rename `RSYNC_OK` → `PUBLISH_OK`. (No actual self-rsync, so no corruption risk.)
- **A broken Mac `crontab` line** (`0 7 * * * ./scripts/daily_sync.sh …`) used a
  relative path and silently failed for weeks (cron CWD = `$HOME`). Being removed
  — the droplet is the sole runner. The Mac is dev-only; nothing schedules there.
- **(RESOLVED 2026-08-10) `compute_scores.py` re-score was slow (~78 min) + WAL-heavy
  (~5GB).** It wrote all ~252k score updates in ONE `executemany`+commit; because an
  `UPDATE ... SET score` rewrites the WHOLE record (incl. `body_text_cn` overflow
  pages), touching every row rewrote ~5GB of unchanged body text into one transaction
  the app's read connection pinned (no mid-pass checkpoint → reads slowed
  quadratically). Fix (all score-preserving): (1) diff computed scores vs stored and
  UPDATE only CHANGED rows — a full re-score now writes ~hundreds of rows, not 252k;
  (2) batched commits (5k) + periodic PASSIVE checkpoint + final TRUNCATE cap the WAL;
  (3) stream the body cursor instead of `fetchall()` (was materializing ~4GB on a 4GB
  box); (4) an ANY-term regex precheck skips the 40-term scan for docs with no AI
  terms. Verified: a re-score right after a full run wrote **354/252,318 rows
  (251,964 unchanged), WAL 0, ~1–2 min** vs the old ~78min/5GB.
