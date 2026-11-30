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

## Revision 1, 2026-11-30: event list built (before any result was computed)

Recorded here because section 1 is not edited.

- **S1 tagging moved from sentence to clause level.** Run on the plan texts, the sentence rule
  tagged the 2023 plan to UF and POLLEG through its preamble (a sentence naming 全国政协机构 and
  依法治国 beside the verb 优化). Keyword and verb must now share a clause (split on ，and ：),
  and 依法治国 is dropped from the POLLEG keywords. Both changes were made after reading the
  derived quotes and before any fall was matched. The 25 derived plan events and their quotes
  are in `institutional_changes.json` → `derived_plan_events` [corpus].
- **Two judgments under the 1.4 rule**, stated so they can be disputed: the November 2015 CMC
  reform work conference is excluded (it deployed the reform; the first structural act is the
  31 December 2015 creation of the army command, Rocket Force and Strategic Support Force), and
  the October 2014 decision is counted once for POLLEG with its circuit-court implementation
  (2015-01, 2016-12) merged into it.
- **What the corpus can and cannot date.** 19 targeted events: 14 carry a verified corpus quote,
  of which 4 are contemporaneous and 10 retrospective; 4 retrospective quotes are undated and
  their months are [recalled]; 4 events have no corpus document at all (the April 2017 corps
  reorganisation, the July 2017 academies, the 2015 and 2017 energy SOE mergers) and are
  [recalled]. The 2013 plan is held only as a press conference and one reply, so its energy and
  coast-guard changes cannot be tagged [recalled]. A sensitivity run uses corpus-verified events only.
- **The sweeps found nothing after April 2024.** A title sweep of 78,555 central documents and a
  body sweep of eight structural phrases found no PLA, PAP or CMC reorganisation between 2024-05
  and 2026-11, and no central structural change of any listed system after the 2023 plan's
  implementation, apart from an SOE founding (国家数据集团, 2026-10) outside the SOE system as
  defined [corpus, absence within the corpus only; the corpus is not a census of military news].

## Revision 2, 2026-11-30: results

**Corrections to Revision 1.** The targeted list has **18** events, not 19: 14 with a verified
corpus quote (5 contemporaneous, 9 retrospective, of which 4 are undated or year-only with the
month [recalled]) and 4 with no corpus document [recalled]. The plan tagging derived **24**
events, not 25 (1 for 2013, 14 for 2018, 9 for 2023). In all, 42 events on 42 distinct
system-months.

Every statistic in this section is **[inferred]**: computed by
`build_restructuring_test.py` from the three data files and written to
`data/purges/restructuring_results.json`. The inputs carry their own labels. Of the 66 fall
dates, 26 rest on a verified corpus quote, 26 on an officials.db sentence, 8 are [recalled],
1 is [web, not in corpus] and 5 are plenum-date fallbacks [inferred, counted from
`officials.json` and `fall_sample.json`].

### 2.1 What the test ran on

- **66 persons** (T1 15, T2 4, T3 47). Censoring leaves **65** eligible at 6 months, **56** at
  12 and **39** at 24 [inferred].
- **Own-system base rates at W = 12** [inferred]: MIL 0.40, SOE 0.35, POLLEG 0.30, UF 0.23,
  AGRI 0.23, FIN 0.20, PROV 0.15, SC_ADMIN 0.15, FOREIGN 0.08, EMERG 0.08. At W = 24 MIL is
  0.61 and PROV 0.33. The PLA restructured so often in 2014 to 2018 that a military hit is worth
  little; a foreign-affairs hit would be worth a lot, and there is none.

### 2.2 Primary test: null, as predicted

All tiers pooled, forward. H = persons with an own-system change in the window; E = expected
from the per-system base rates [inferred]:

| window | n | H | E | excess per person (95% cluster bootstrap) | p, common shift | p, Poisson-binomial | p, system permutation |
|---|---|---|---|---|---|---|---|
| 6 months | 65 | 6 | 10.2 | −0.06 (−0.14 to 0.03) | 0.74 | 0.96 | 0.66 |
| **12 months (primary)** | **56** | **11** | **14.3** | **−0.06 (−0.18 to 0.09)** | **0.71** | 0.89 | 0.39 |
| 24 months | 39 | 17 | 17.4 | −0.01 (−0.15 to 0.13) | 0.63 | 0.62 | 0.16 |

Falls are followed by a restructuring of the fallen official's own system slightly *less* often
than the calendar predicts, and the interval comfortably includes zero. The 12-month result does
not move when 薄熙来 is dropped (−0.06), when the five plenum-fallback dates are dropped (−0.05),
when only corpus-verified events are used (−0.06), or when the comprehensive plans are removed
and only targeted changes count (0.00) [inferred].

**The reverse direction is no different.** Restructuring in the 12 months *before* a fall:
9 of 56 against 13.3 expected. Of persons with a change on only one side, 7 have it after the
fall and 5 before (two-sided sign test p = 0.77) [inferred]. Sequence cannot separate "falls
clear the way for restructuring" from "restructuring exposes people to falls", because on this
sample neither happens more than the calendar implies.

The system-permutation p is uninformative inside a one-system subset (MIL) or one where every
member faces the same events (PROV), where it is 1.0 by construction.

### 2.3 Predictions against results

| | prediction | result | verdict |
|---|---|---|---|
| P1 | pooled W = 12 excess within ±0.10, p ≥ 0.05 | −0.06, p (shift) 0.71 | **held** |
| P2 | MIL forward excess positive at 6 or 12 months, driven by 郭伯雄, 范长秘, 牛志忠, 李尚福, 魏凤和, 李玉超 | all six named cases hit at 12 months, but MIL is **negative**: −0.11 at 6, −0.10 at 12 (6 of 20 against 8.0); +0.06 only at 24 | **failed on sign**: the named drivers were right, the misses outnumber them |
| P3 | the 2025-10 cluster of generals is a forward miss and pulls MIL to or below base | 0 of the 8 eligible 2025-10 MIL persons has a MIL change within 12 months; without them MIL at 12 months is +0.10 (p shift 0.35) | **held** |
| P4 | MIL reverse ≥ forward at 24 months | 8 and 8 of 12; one-sided cases 4 and 4 | **held** (equal) |
| P5 | 杨晶, 孙政才, 周永康, 李东生 look striking one by one | all four hit (2018-03, 2018-03, 2014-10, 2014-10) | **held**, and they belong to the unanticipated result below |

[all inferred]

### 2.4 An unanticipated split by rank (secondary subsets; read with care)

The tier split was pre-registered as a secondary cut. Its direction was not predicted.

| subset, forward | W | n | H | E | excess (95% CI) | p shift | p Poisson-binomial | reverse H / E |
|---|---|---|---|---|---|---|---|---|
| T1, 副国级+ | 12 | 12 | 7 | 3.3 | +0.31 (0.03 to 0.57) | 0.070 | 0.020 | 1 / 3.1 |
| T1, 副国级+ | 24 | 11 | 9 | 5.1 | +0.36 (0.16 to 0.51) | 0.083 | 0.014 | 2 / 4.6 |
| T2 + T3 (CMC members, CC expellees) | 12 | 44 | 4 | 11.0 | −0.16 (−0.25 to −0.04) | 0.98 | 1.00 | |
| T2 + T3 | 24 | 28 | 8 | 12.4 | −0.16 (−0.29 to 0.00) | 0.95 | 0.98 | |

[inferred; the T2 + T3 rows are in the `exploratory_not_preregistered` block of the results file]

At the top, 9 of 11 falls were followed within two years by a restructuring of the person's own
system and only 2 were preceded by one (persons with a change on one side only: 7 after, 0
before; sign test p = 0.016) [inferred]. Below the top, falls are followed by own-system
restructuring *less* often than chance. The T1 hits:

| person | fell | system | first own-system change after | months |
|---|---|---|---|---|
| 周永康 | 2014-07 | 政法 | 2014-10 rule-of-law decision, SPC circuit tribunals [corpus 900164898] | 3 |
| 令计划 | 2014-12 | 统战 / 政协 | 2015-09 central united-front leading group [corpus 900164867] | 9 |
| 苏荣 | 2014-06 | 统战 / 政协 | 2015-09, same | 15 |
| 郭伯雄 | 2015-07 | military | 2015-12 army command, Rocket Force, SSF [corpus 900223428] | 5 |
| 徐才厚 | 2014-03 | military | 2015-12, same | 21 |
| 杨晶 | 2018-02 | State Council secretariat | 2018-03 plan: new Central Party School (National Academy of Governance) [corpus 900164761] | 1 |
| 孙政才 | 2017-07 | Chongqing | 2018-03 plan, local reform round [corpus 900164761] | 8 |
| 李尚福 | 2023-10 | military | 2024-04 Information Support Force [corpus 900268297] | 6 |
| 魏凤和 | 2023-09 | military | 2024-04, same | 7 |

Misses: 薄熙来 (2012-03) and 秦刚 (2023-07, foreign affairs, no change within 24 months).
何卫东 (2025-10) is eligible only at 12 months and misses.

**Why this is a lead and not a finding.**

1. **The clustering-robust null does not reject.** Under the common-shift null, which keeps the
   calendar clustering of falls, 7% (12 months) and 8% (24 months) of shifts do as well. Only the
   Poisson-binomial null, which wrongly treats falls as independent, goes below 0.05 [inferred].
2. **Nine hits are five events.** 徐才厚 and 郭伯雄 share the December 2015 military changes,
   令计划 and 苏荣 the September 2015 leading group, 李尚福 and 魏凤和 the April 2024 force,
   孙政才 and 杨晶 the 2018 plan [inferred]. Leave-one-person-out keeps the Poisson-binomial p
   between 0.005 and 0.031 at 24 months; with five events no leave-one-event-out check can be strong.
3. **Some of the changes were already under way before the fall.** The military reform leading
   group dates from March 2014 [corpus 900234538], sixteen months before 郭伯雄's expulsion; the
   2018 plan was adopted by the 19th CC Third Plenum at the end of February 2018 [recalled],
   within days of 杨晶's demotion on 24 February 2018 [corpus, via `officials.json`]. A fall that
   follows a decision cannot have cleared the way for it.
4. **A term-start confound fits the same data.** The T1 falls of 2014 to 2015 and of 2023 sit in
   the first two years of a leadership term, which is also when the reorganisations were launched
   (2013 to 2016, 2018, 2023 to 2024). Rank may simply index who is removed early in a term. The
   T2 + T3 sample cannot test this: its 2014 to 2015 falls are mostly provincial (no provincial
   event until 2018), and its 2024 to 2025 falls come after the 2023 round.
5. **Many cells.** 66 pre-registered cells were computed. None reaches p < 0.05 on the primary
   (common-shift) null. Three reach it on the Poisson-binomial null, all T1 or overlapping T1
   (T1 at 12 and 24 months; targeted events only at 24 months, where T1 supplies 7 of the 14
   hits) [inferred]. A label-permutation contrast between T1 and the rest (difference in excess
   0.47 at 12 months and 0.51 at 24, p < 0.001) is exploratory and assumes exchangeable persons,
   which point 4 says they are not.

### 2.5 The 2025 military cluster

Nine senior officers were placed under investigation on 17 October 2025 [corpus 900266955], and
the 20th CC Fourth and Fifth Plenums confirmed the expulsion of 25 people reviewed by the CMC
(9 and 16) [corpus 900266947, 900206931]. This is the largest burst of falls in the sample. In
the twelve months after it the corpus records **no** PLA, PAP or CMC reorganisation [corpus,
absence: the title and body sweeps logged in `institutional_changes.json` meta]. If falls cleared
the way for structural change, this is where it should show, and it does not, at least not yet
and not in the corpus. The corpus is not a census of military announcements, so an unrecorded
reorganisation would reverse this point. It is the single check most worth making by hand,
against the Ministry of National Defense's own releases.

### 2.6 What would change the answer

- **The missing 2017 to 2022 falls.** The 18th CC Seventh Plenum and all 19th CC plenum lists are
  not in the corpus, so T3 has no case between 2016-10 and 2023-12. Adding them would test the
  term-start reading directly, since falls in 2019 to 2021 sit far from any comprehensive plan.
- **Provincial restructuring is national only.** PROV events are the 2018 and 2023 plans' local
  rounds; no province-specific change (a new area, a merged bureau) is listed. That lowers the
  PROV base rate and the PROV hits together, so the direction of the bias is unclear.
- **Four events are recalled only** (the 2017 corps and academy reorganisations, two energy SOE
  mergers). Dropping them leaves the pooled 12-month excess at −0.06 [inferred].
- **System assignment is coarse.** 马兴瑞 is AGRI by his post at the fall, not Xinjiang; 易会满 and
  孙绍骋 are placed by the sinecure rule. Each moves at most one cell.
- **17 persons have no usable date** (16 Fifth Plenum expellees and 李云泽, removed from Party
  posts) and are excluded; their windows would be open in any case.
- **Timing is not causation**, in either direction, whatever the counts.

### 2.7 Headline

- On the pre-registered primary test, **falls are not followed by restructuring of the fallen
  official's own system more often than the calendar predicts**: 11 of 56 against 14.3 expected
  at 12 months, excess −0.06 per person (−0.18 to 0.09), p 0.71 [inferred].
- **Nor does restructuring precede falls**: 9 of 56 against 13.3 [inferred]. On this sample the
  two are not sequenced in either direction beyond their shared calendar.
- **The 副国级+ tier is the exception**: 9 of 11 followed within 24 months, 2 preceded (7 to 0 on
  one-sided cases), excess +0.36 (0.16 to 0.51); but p = 0.08 on the clustering-robust null, the
  nine hits come from five events, and two of those were decided before the fall [inferred].
- **Below the top it reverses**: 4 of 44 CMC members and CC expellees were followed within 12
  months against 11.0 expected [inferred], driven by provincial officials and by the 2025
  military cluster, which no recorded reorganisation followed.
- The sharpest reading the data supports: **the removals at the very top coincided with the
  opening phase of each reform cycle, and the mass removals below them did not.** Whether rank,
  timing within the leadership term, or both is doing the work cannot be told from 11 cases.

## Revision 3, 2026-11-30: pre-registration of the 2017-2022 extension (written and committed before any extended-sample result was computed)

Recorded as a revision because sections 1 and 2 are not edited. At the time of this commit the
extended sample and the event list are fixed in `fall_sample.json` and
`institutional_changes.json`, and no fall in the extended sample has been matched to any event.
The only runs made after Revision 2 are a reproduction of the Revision 2 results by the
modified script (byte-identical output) and synthetic unit tests.

### 3.1 What was added, and from where

- **In all, 127 persons are added (18 T3, 109 T4), for 193 in the extended sample** [inferred].
- **T3 extension, CC expellees of the missing plenums.** The 18th CC Seventh Plenum confirmed 12
  expulsions (孙政才 is already T1, so 11 are new) [web, not in corpus:
  gov.cn/zhuanti/2017-10/14/content_5231758.htm, quote "确认中央政治局之前作出的给予孙政才、黄兴国、
  孙怀山、吴爱英、苏树林、王三运、项俊波、王建平、田修思、李云峰、杨崇勇、莫建成开除党籍处分"; ingested to
  the scratch DB]. The 19th CC Seventh Plenum confirmed 3 (傅政华, 沈德咏, 张敬华) [corpus 900269692]. Fall dates
  come from the CCDI investigation notices (Internet Archive copies and reprints); for 吴爱英,
  王建平 and 田修思 no notice before the plenum was found and the plenum date is a late-bound
  fallback, as for the five of section 1.3.
  The 19th CC Third, Fourth and Fifth Plenum communiques were fetched from gov.cn and confirm no
  expulsion (the Fourth gives 刘士余 留党察看); the Sixth is held [corpus 900220120] and has none.
  The 19th CC First and Second Plenums were not checked [recalled: none]. So the 19th Central
  Committee lost only 3 members by plenum-confirmed expulsion, all in 2021 to 2022.
- **T4, a new tier: centrally managed cadres (中管干部) expelled from the Party whose fall is in
  2017-01 to 2022-12, not already in T1 to T3.** **109 persons**: 13 with a fall in 2017, 22 in 2018, 17 in 2019, 17 in 2020, 17 in 2021, 23 in 2022; 9 at 正部级 and 100 at 副部级; by system 81 PROV, 5 FIN, 4 SOE_OTHER, 3 DISC, 3 POLLEG, 2 each PROP, SOE, MKTREG, NDRC, 1 each MOF, MASS, TRANSPORT, INDUSTRY, EDU [inferred, counted from `fall_sample.json`]. Enumerated from the two English
  Wikipedia lists of officials implicated in the campaign (2012-2017 and 2017-2022, raw wikitext of
  2026-11-30), which list only CCDI-opened cases at 副部级 and above. Wikipedia is the enumeration
  aid only: every row was re-sourced to an official text, the CCDI or Xinhua release as reprinted
  on news.cn, xinhuanet.com, people.com.cn, 12371.cn, chinanews, cctv, gov.cn or thepaper, or, where
  no reprint was found, an Internet Archive copy of the ccdi.gov.cn page (ccdi.gov.cn itself was not
  contacted). Each row carries a first-action URL and an expulsion URL, each with a quote checked
  as an exact substring of the fetched page on 2026-11-30. Reprints on mapped hosts (165 pages)
  were ingested into the scratch DB `/mnt/cg_work/purges/documents_purges.db` (not merged) and
  are labelled [scratch db]; the script re-verifies all 176 such quotes against that DB (0
  failures). 93 quotes rest on Internet Archive copies and are labelled [web, not in corpus].
  **This is not a census.** Wikipedia omits some cases (苟仲文, 2022, is one we know of), and the
  military is absent: below the CC, PLA cases of 2017 to 2022 were not announced case by case.
- **The 17 undated Fifth Plenum persons.** An official action earlier than the plenum was found for
  4 (张林 and 李伟, removed as NPC deputies, announced 2025-09-12 and 2026-02-26; 李云泽, removed by
  the Sichuan congress, announced 2026-06-26; 钟绍军, announced 2026-08-28) [web, not in corpus:
  npc.gov.cn and news.cn announcements]. Only 张林 and 李伟 fall early enough to enter any window.
  The other 13 have no official trace before the plenum that we could find and stay excluded.

### 3.2 Rules fixed now, before any result

1. **Tier span.** T4 falls can only occur in 2017-01 to 2022-12, so a T4 person's base rate, and
   his placebo dates under the common-shift null, run over that span, not over 2012-11 onward.
   Without this the T4 base rate would be computed over a calendar in which T4 falls could not
   occur, and the 2018 and 2023 provincial rounds (2 events in 72 sampled months against 2 in
   157) would read as an excess that is a property of the sampling window. The uniform-span run
   is reported as a sensitivity cell. Code: `run_window` `span`; test
   `test_person_span_sets_base_rate_and_shift_range`, and `test_no_span_is_the_preregistered_global_span`
   pins that the original run is unchanged.
2. **New central systems** for posts the section 1.3 list did not cover: PROP (propaganda, CAC,
   press and broadcasting, culture and tourism), NATRES, MKTREG (market regulation, quality
   inspection, food and drugs, IP), NPC (an NPC sinecure held more than 3 years after the line
   post), MASS (科协 and other mass organisations), NDRC (incl. the grain reserve bureau), SOE_OTHER
   (non-energy, non-financial central SOEs). Their keywords are in `institutional_changes.json`; the
   plans are tagged for them by the unchanged clause rule. SOE_OTHER has no events and its persons
   contribute nothing to H or to E.
3. **Readings of the 1.3 rules, made explicit.** A sinecure defers to the line post when the fall is
   within 3 years of LEAVING the line post. A retired person, including one described as having
   once held (曾任) a sinecure, takes his last line post. A provincial court, procuratorate or
   public-security post is PROV. A university run by the Ministry of Education is EDU even when it
   carries a city name. Every rule assignment and the four hand overrides, each with a reason, are in
   `fall_sample.json` (`system_basis`).
4. **A removal the source states as a resignation is not an action against the person.** The fall
   date then falls back to the expulsion announcement and is flagged `expulsion fallback` (one
   person, 陈国强). The fallback-dropped sensitivity cell drops these and the plenum fallbacks.
5. **Non-expelled persons are not T4.** T4 is defined by expulsion. Six sourced persons given
   留党察看 or 撤销党内职务 (陈质枫, 刘士余, 李庆奎, 赵仕杰, 李佳, 李泽峰) are listed in
   `rev3_excluded`; six 2017 rows Wikipedia itself records as not expelled (李立国, 杨焕宁, 陈传书,
   窦玉沛, 李建波, 王仲田) were not sourced.
6. **The military gap (memo 2.5), hand-checked.** All 390 Ministry of National Defense releases
   from 2025-09-10 to 2026-11-30 in four sections (例行新闻发布, 权威发布, 例行记者会, 专题记者会)
   were fetched and every sentence with a structural phrase read. One candidate: the October 2026
   regular press conference reports a CMC decision that some academies' internal colleges are
   "新组建或改建" and that 士官学校 become 军士（警士）学院 [scratch db, mod.gov.cn
   .../lxjzh_246940/16496949.html, quote "新组建或改建部分内设学院"]. **Decision: excluded from the
   primary event list** under section 1.4, because it creates and renames sub-units inside academies,
   not a service, theatre, CMC organ, the PAP, or a unit at academy level (the 2017-07 precedent
   re-formed whole academies). It enters only the sensitivity cells `ext_*_with_mil_2026_10`. It is
   decisive for those cells: 2026-10 is exactly 12 months after the 2025-10-17 cluster.
7. **The three judgment calls of 2.6, resolved.** All three stay as assigned, because the
   pre-registered rule decides each and the alternatives were checked to move no cell: 马兴瑞 (fell
   2026-04, eligible only at 6 months) held 中央农村工作领导小组副组长 at the fall, which is not a
   sinecure under the 1.3 definition (an NPC or CPPCC committee post or CPPCC seat), so AGRI; neither
   AGRI nor PROV:xj has an event in 2026-05 to 2026-10. 易会满 (fell 2025-09) left the CSRC 19 months
   before, within 3 years, so FIN; neither FIN nor UF has an event after 2025-09. 孙绍骋 (fell
   2026-01) left Inner Mongolia within 3 years, so PROV:nm; neither PROV nor NPC has an event after
   2026-01. Recorded per person in `fall_sample.json` (`judgment_call`).

### 3.3 Tests and predictions

**P6, extended pooled test (primary for the extension).** All tiers, T4 on its span, W = 12,
forward, p from the common-shift null. Prediction: **H1 not supported**, excess within ±0.10 per
person and p ≥ 0.05, as in 2.2. Reason: the extension adds mostly provincial deputies, whose own
system restructures only in the 2018 and 2023 rounds, and on its own span the base rate already
prices that calendar.
Secondary cells, all reported: W = 6 and 24; the reverse direction; `ext_all_uniform_span`
(every person on the 2012-11 span); `ext_excl_fallback_dates`; `ext_corpus_events_only`;
`ext_T1_T2_T3` (the original tiers with the rev3 T3 rows); `ext_T3_rev3_only`; `ext_T4`;
`ext_MIL`, `ext_PROV`, `ext_other_central`; `ext_all_with_mil_2026_10` and
`ext_MIL_with_mil_2026_10` (the hand-check candidate of 3.2 point 6). Output:
`data/purges/restructuring_results_ext.json`, by `build_restructuring_test.py --extended`.

**P7, confirmatory out-of-sample test of the rank finding of 2.4.** The 2.4 lead was found on
副国级+ falls. There is no 副国级+ fall in 2017 to 2022 outside the sample already used (孙政才 and
杨晶 are T1, 房峰辉 and 张阳 T2), so a test on new 副国级+ falls is impossible. The hypothesis is
therefore tested at the highest rank the new falls contain: **persons new in Revision 3, fall in
2017-01 to 2022-12, rank 正部级 or above** (cell `oos_top`, 17 persons: 9 T4 and 8 T3 rev3), with base rates and
placebo shifts over 2017-01 to 2022-12.
- Primary cell: **forward, W = 24**, the window of the 2.4 lead.
- **Supported** if the excess per person is ≥ +0.15 AND p (common shift) ≤ 0.10.
  **Refuted** if the excess is ≤ 0. **Inconclusive** otherwise.
- Secondary: W = 12; the contrast of `oos_top` against `oos_rest` (副部级) by label permutation;
  the forward-versus-reverse sign test.
- **Prediction: not supported** (refuted or inconclusive). Reason: point 4 of 2.4, the term-start
  confound. If rank itself mattered, the top new falls of 2019 to 2021, far from any plan, would
  hit; we expect them to miss, and the top falls of 2017 and 2022 to hit only where a plan follows.
- The four in-sample 2017-2018 top persons are reported separately (`in_sample_top_2017_2022`) and
  are not part of the test.

**P8, term timing, descriptive.** Among new falls of 2019-01 to 2021-02 (no comprehensive plan
within 24 months ahead for any system), forward hits at W = 12 will come only from the SOE (2019-12)
and AGRI (2021-02) targeted events; we predict at most 3 such hits.

Code and data frozen by this commit: `scripts/rnd/purges/build_fall_extension.py` (assembles
T3 rev3 and T4 from the sourcing files, applies the system rules and overrides),
`build_restructuring_test.py` (`--extended`, `span`, `verify_scratch`), `fall_sample.json`,
`institutional_changes.json`; `scripts/ingest_urls.py` gained explicit host rows for the
people.com.cn channels, two Xinhua regional hosts, m.news.cctv.com and www.mod.gov.cn.

Anything learned after this commit is appended as Revision 4.

## Revision 4, 2026-11-30: results of the 2017-2022 extension

Run once, after the Revision 3 commit (f415211), by `build_restructuring_test.py --extended`;
output `data/purges/restructuring_results_ext.json`. Every number in this section is
**[inferred]**, computed from the frozen inputs, whose own labels are given in Revision 3. The
quote check passed with 0 failures (70 corpus, 27 officials.db, 176 scratch db).

### 4.1 P6, the extended pooled test: null, as predicted

193 persons; censoring leaves 190 eligible at 6 months, 180 at 12 and 162 at 24.

| window, forward | n | H | E | excess per person (95% CI) | p, common shift | p, Poisson-binomial |
|---|---|---|---|---|---|---|
| 6 months | 190 | 20 | 27.3 | −0.04 (−0.09 to 0.03) | 0.82 | 0.95 |
| **12 months (primary)** | **180** | **48** | **49.4** | **−0.01 (−0.11 to 0.10)** | **0.61** | 0.63 |
| 24 months | 162 | 81 | 74.3 | +0.04 (−0.07 to 0.15) | 0.12 | 0.16 |

**P6 held.** Adding 127 falls, 109 of them below the Central Committee, leaves the answer of 2.2
unchanged: falls are not followed by restructuring of the fallen official's own system more
often than the calendar predicts. The reverse direction is also at base (33 of 180 against 35.5
at 12 months). Persons with a change on one side only split 40 after and 25 before at 12 months
(sign test p = 0.08), a lean toward "after" that does not reach the pre-registered standard.

The new tier alone is flat: T4, 28 of 109 against 31.6 at 12 months (−0.03, p shift 0.89) and
51 against 51.1 at 24. So is PROV, the bulk of it (24 of 109 against 29.0 at 12 months).

**The span rule of 3.2 point 1 mattered, in the direction stated before the run.** With every
person on the 2012-11 span (`ext_all_uniform_span`) the same falls read as an excess: +0.07 at 12
months (48 against 34.8, p shift 0.08) and +0.14 at 24 (81 against 58.8, p shift 0.04). That
excess is a property of the sampling window, which holds two provincial rounds in six years
against two in thirteen, not of the falls.

### 4.2 P7, the confirmatory out-of-sample rank test: inconclusive

`oos_top`: the 17 new persons at 正部级 or above with a fall in 2017-01 to 2022-12, on that span.

| window, forward | n | H | E | excess (95% CI) | p, common shift | p, Poisson-binomial | reverse H / E |
|---|---|---|---|---|---|---|---|
| 12 months | 17 | 10 | 5.1 | +0.29 (−0.01 to 0.53) | 0.07 | 0.01 | 4 / 3.7 |
| **24 months (primary)** | **17** | **12** | **8.1** | **+0.23 (−0.03 to 0.43)** | **0.25** | 0.04 | 7 / 7.0 |

By the pre-registered rule (supported if excess ≥ +0.15 AND p shift ≤ 0.10; refuted if excess
≤ 0) the primary cell is **inconclusive**: the excess clears the bar, the clustering-robust p does
not. **P7 as predicted ("not supported") held, but only in its weaker branch:** the direction of
the 2.4 lead replicated out of sample, and the test that respects the clustering of falls could
not distinguish it from calendar alignment. The secondary contrast against the 103 new 副部级
falls on the same span (`oos_rest`, +0.02 at 24 months) is positive at every window
(difference in excess +0.18, +0.31, +0.21 at 6, 12 and 24 months; one-sided label-permutation p
0.03, 0.006, 0.05), with the exchangeability caveat of 2.4 point 5.

**Where the top-rank hits fall, which is the reason the common-shift p stays high:**

| fall | top-rank persons | hits at 24 months |
|---|---|---|
| 2017-03 to 2018-09 | 孙怀山, 王三运, 项俊波, 吴爱英, 王建平, 田修思, 鲁炜, 刘新齐, 努尔·白克力 | 9 of 9 (the 2017-07 to 2018-03 changes and, for 努尔·白克力, the 2019-12 pipeline company) |
| 2019-01 to 2021-02 | 赵正永, 秦光荣, 胡怀邦, 王富玉 | 0 of 4 |
| 2021-10 to 2022-07 | 傅政华, 沈德咏, 肖亚庆, 盛光祖 | 3 of 4 (the 2023 plan; 盛光祖's TRANSPORT is not tagged by it) |

Every top-rank hit is a fall in the eighteen months before a comprehensive plan, and every
top-rank fall in the middle of the term misses. That is the pattern the prediction named (P7,
reason) and point 4 of 2.4 described. What makes rank look predictive is that **the top falls
are bunched in the run-up to a Party congress**: 8 of the 17 fell in 2017, against 13 of the 103
副部级 falls [inferred]. The 18th Central Committee's own members were removed before the 19th
Congress and confirmed at its last plenum, and the 2018 plan followed five months later. Rank
and timing within the term are confounded in these data, and the common-shift null, which keeps
the bunching, cannot separate them. Three of the nine 2017 hits rest on the plenum-fallback date
(吴爱英, 王建平, 田修思); without them 9 of 14 hit against 7.0 expected [inferred, exploratory].

### 4.3 P8 and the other cells

- **P8 held**: of 38 new falls between 2019-01 and 2021-02, one has an own-system change within
  12 months (云公民, SOE, 2019-12 pipeline company).
- The original tiers with their 18 new rows (`ext_T1_T2_T3`): +0.03 at 12 months (p shift 0.41),
  +0.13 at 24 (30 of 53 against 23.3, p shift 0.03). The 24-month cell is driven by the new
  18-7 and 19-7 expellees (`ext_T3_rev3_only`: 13 of 14 hit within 24 months against 5.8
  expected), who are the same pre-congress bunch as in 4.2. It is a secondary cell and is read
  the same way.
- Central systems other than MIL and PROV: +0.19 at 24 months (26 of 44 against 17.7, p shift
  0.01); in this sample central officials, too, are concentrated in 2017 and 2021-22.
- **The military hand-check candidate (3.2 point 6) is decisive for MIL, not for the pool.**
  With the October 2026 academy decision counted, MIL at 12 months goes from 8 of 23 (−0.05) to
  16 of 23 against 9.5 (+0.28, p shift 0.14), because it lands exactly 12 months after the
  2025-10-17 cluster; the pooled 12-month cell goes from −0.01 to +0.03 (p shift 0.19). Under the
  section 1.4 rule it stays excluded, so section 2.5 stands with a qualification: the MND did
  announce a CMC structural decision in the twelfth month, below the level the rule counts.
- Dropping the four fallback-dated persons, or using corpus-verified events only, moves the
  12-month pooled excess by at most 0.005.

### 4.4 Headline

- **With 2017 to 2022 added, the pooled answer is still null**: 48 of 180 falls followed within
  12 months by an own-system restructuring against 49.4 expected, excess −0.01 (−0.11 to 0.10),
  p 0.61 [inferred].
- **The rank lead of 2.4 replicates in direction out of sample but not in significance**: 12 of
  17 new 正部级+ falls followed within 24 months against 8.1 expected, excess +0.23, p 0.25 on
  the clustering-robust null; inconclusive by the pre-registered rule [inferred].
- **The data point to timing, not rank**: every top-rank hit is a fall shortly before a
  comprehensive plan, every mid-term top-rank fall misses, and top-rank falls are bunched before
  congresses. Separating rank from term timing needs top-rank falls in mid-term years, and the
  record has few: 4 in 2019 to 2021 here [inferred].
- **Not a census**, as Revision 3 says: Wikipedia-enumerated CCDI cases at 副部级+, no PLA
  officers below the CC, and 13 Fifth Plenum expellees still undated.
