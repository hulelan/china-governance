# Did big falls precede restructuring of the fallen official's own system?

*2026-11-30. Follows section 5 of `purges-deputy-national.md`, where 10 of 11 副国级+ cases
had a listed institutional change within 24 months against a 77% base rate: indistinguishable
from chance. This memo sharpens that test. Data: `data/purges/officials.json`,
`data/purges/fall_sample.json`, `data/purges/institutional_changes.json`. Script:
`scripts/rnd/purges/build_restructuring_test.py`.*

Evidence labels: **[corpus]** a document id and a quote that is an exact substring of its
title or body; **[officials.db]** a sentence that is an exact substring of the Baidu Baike
career text held in officials.db (a third-party text, not an official one); **[web, not in
corpus]** a URL not held; **[recalled]** general knowledge, unverified; **[inferred]** a number
we computed or a judgment we made.

## 1. Pre-registration (written and committed before any fall was matched to any change)

### 1.1 Why the first pass could not answer the question

It matched every fall against every change. With eight changes spread over ten years, almost
any 24-month window holds one, so a hit says nothing. Three things make a sharper test:

1. **Own-system matching.** A fall is linked only to a change in the system the fallen official
   belonged to. A fall in the military is not "followed by" a provincial reform round.
2. **A per-system null.** The expected hit rate for a person is the share of calendar months
   from which a change *in his system* falls within the window. A system that restructures
   often (the PLA in 2015 to 2018) has a high expected rate, and a hit there is worth little.
3. **A larger sample and a reverse-direction control.** Lower tiers are added, and the same
   count is made for changes in the W months *before* each fall. If restructuring causes falls
   (a reform abolishes posts, exposes accounts, removes protectors) rather than falls clearing
   the way for restructuring, the reverse count will be as large or larger.

### 1.2 Hypotheses

- **H1 (forward).** More falls are followed within W months by a restructuring of the
  official's own system than the per-system calendar base rate predicts.
- **H0.** Own-system restructuring follows falls at the base rate: its timing is set by its
  own calendar (Party congress and NPC cycles, the military reform programme), not by falls.
- **H2 (reverse, control).** Own-system restructuring *precedes* falls more often than the base
  rate predicts. H1 and H2 are not exclusive; if both hold, sequence cannot identify direction.

### 1.3 Sample (fixed in `data/purges/fall_sample.json`)

| tier | definition | persons |
|---|---|---|
| T1 | 副国级 and above, from `officials.json` (incl. 薄熙来, flagged: fell before the 18th Congress; reported with and without) | 15 |
| T2 | CMC members who were not vice-chairs | 4 |
| T3 | 18th CC 4th/5th/6th and 20th CC 3rd/4th/5th plenum expellees not in T1/T2 | 47 with a usable date + 17 excluded (date unknown, 2026-10 plenum) |

The 18th CC 7th plenum and all 19th CC plenums are not in the corpus, so **2017 to 2022 falls
at CC rank are missing from T3**. This is a sample of what the corpus documents, not a census.

**Fall date**: the first public official action (investigation announced, removal from post or
as NPC deputy, suspension, demotion, expulsion), earliest of those recorded. Source priority for
T3: corpus, officials.db, recalled, then the plenum date as a late-bound fallback (5 persons:
杨金山, 余远辉, 牛志忠, 孙金明, 张凤中). A fallback date is later than the true fall, which
shifts the forward window later; a sensitivity run drops these five.

**System**: one of MIL, POLLEG, DISC, UF, FOREIGN, SC_ADMIN, AGRI, SOE, EMERG, INDUSTRY, FIN,
TRANSPORT, EDU, or PROV:<province>, by the post held at the fall (rules and every assignment in
`fall_sample.json`). Any sub-national post is PROV; anyone reviewed by 中共中央军事委员会 at
the plenum is MIL; a sinecure taken within 3 years of a line post defers to the line post.

### 1.4 What counts as an institutional change

An official act that **creates, abolishes, merges, transfers (转隶 / 划入 / 划归) a body, or
changes its leadership or command line**, where the body is a State Council ministry or
commission or a bureau under one, a central Party organ, leading small group or commission, a
PLA service, theatre, CMC organ or the PAP, or a province's Party and government organs as a
whole (a provincial reform round). Three sources, collected over 2010-01 to 2026-11 with the
same rule for every system:

- **S1, comprehensive plans**: 国务院机构改革和职能转变方案 (2013-03), 深化党和国家机构改革方案
  (2018-03), 党和国家机构改革方案 (2023-03). A plan is an event **for system s** when a sentence
  of the plan text held in the corpus contains a keyword of s and a structural verb
  (组建 撤销 不再保留 划入 划归 整合 合并 转隶 调整 设立 成立 改为 优化 重新组建 职责). The
  keywords are fixed in the script before it is run; the matching sentence is stored as the quote.
  PROV is tagged by a sentence about 地方机构改革.
- **S2, targeted central changes**: any qualifying act outside S1, found by a corpus sweep of
  the structural verbs against central body names plus a recall-seeded list, each kept only
  with a corpus quote (contemporaneous or retrospective) or labelled web / recalled.
- **Excluded**: regulations (条例, 规定, 规则) that create no body; personnel changes; 三定
  规定 and implementation notices of a body already restructured by the same decision
  (merged into it, so one decision counts once per system); SOE restructurings, except for
  the SOE system itself (SASAC and the energy groups), where they are the body.

### 1.5 Matching, windows and the nulls

- Months, not days. **Forward hit at W**: a change in the person's system whose month is in
  (fall month, fall month + W]. **Reverse hit**: in [fall month − W, fall month). A change in
  the fall month itself is ambiguous and counts on neither side.
- **W = 6, 12, 24 months.** A person enters window W only if fall + W ≤ 2026-11 (censoring).
- **Base rate b_s(W)**: the share of months m from 2012-11 to 2026-11 − W with a system-s
  change in (m, m + W]. Expected hits E = Σ b_s over eligible persons. Reverse base rate
  likewise over [m − W, m).
- **Null 1, independent placebo dates**: H ~ Poisson-binomial(b). Assumes independent falls,
  which they are not (the nine generals of 2025-10-17 share one date).
- **Null 2, common shift (primary)**: shift every eligible fall by the same k months, circular
  over the placebo span, for every k; p = share of shifts with H ≥ observed. Keeps the clustering
  of falls and the mix of systems, and asks only whether the real calendar alignment is special.
- **Null 3, system permutation**: shuffle system labels across eligible persons (10,000 draws).
  Asks whether the person's *own* system matters, at the real dates.
- **Effect size**: excess per person (H − E) / n, with a 95% interval from a cluster bootstrap
  that resamples fall months (10,000 draws). Also H / E.

**Primary test**: all tiers pooled, W = 12, forward, H against E, p from Null 2.
Secondary: W = 6 and 24; each tier; MIL versus PROV versus the rest; S2 events only; the
reverse direction; dropping the five fallback dates; dropping 薄熙来.

### 1.6 Predictions (made before running)

- **P1, primary: H1 not supported.** Pooled W = 12 excess within ±0.10 per person and p ≥ 0.05.
  Reason: most of the sample are provincial officials of 2014-2015 and 2024-2025, and the PROV
  events (the 2018 and 2023 rounds) fall 2 to 4 years after the first cluster and before the
  second, so PROV should run at or below its base rate.
- **P2, MIL forward positive but weak**: a positive excess at W = 6 or 12, driven by 郭伯雄
  (2015-07, then the November 2015 reform launch), 范长秘 (2014-12), 牛志忠 (2016-10, then the
  April 2017 corps-level reorganisation), and 李尚福, 魏凤和, 李玉超 (2023, then the April 2024
  Information Support Force). Not significant under Null 2.
- **P3, the 2025 military falls are the hard case**: if no MIL reorganisation is found in the
  12 months after 2025-10-17, the largest single cluster of falls in the sample (eight generals
  plus 何卫东) is a forward miss, and that alone pulls MIL to or below its base rate.
- **P4, reverse ≥ forward for MIL at W = 24**: the 2015-2018 reforms precede the 2017-2018
  falls (房峰辉, 张阳) and the April 2024 change precedes 苗华 (2024-11) and the 2025 cluster.
- **P5, a few single-person hits that look striking**: 杨晶 (fell 2018-02; the 2018-03 plan
  merged 国家行政学院 into the Central Party School), 孙政才 (2017-07, then the 2018 reform round),
  周永康 and 李东生 (2014-07 and 2013-12, then the October 2014 rule-of-law decision and the
  National Security Commission). Each is one case and is reported as a case, not as evidence of H1.

Anything learned after this commit is appended below as a dated revision. Nothing above is edited.
