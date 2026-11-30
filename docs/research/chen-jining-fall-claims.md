# What the outlets claim about 陈吉宁's fall, and what the record documents

*2026-11-29. Data: `data/claims/chen-jining-2026.json` (schema in `data/claims/README.md`).
Every claim quote and every evidence quote is re-verified against the stored documents by
`scripts/rnd/claims/verify_claims.py`, which exits non-zero on a mismatch: 61 claim quotes
from 23 documents and 27 evidence quotes, 0 failures on this build.*

Evidence labels used below:

- **[corpus]** a count or a quote over documents stored in `documents.db`. For the claims
  outlets this means the outlet's text is held; it does not mean the outlet's claim is true.
- **[officials.db]** a row of the officials database (career_records / overlaps, rebuilt
  2026-11-25). Not quote-verified.
- **[web, not in corpus]** found by web search, not stored.
- **[recalled]** general knowledge with no document behind it.
- **[inferred]** our reasoning, stated so it can be checked.

Every claim below is an outlet's assertion and is written as one ("大纪元 reported that ...").
Nothing here ranks a claim as true.

## 1. The question and the short answer

The request: rumours connect 陈吉宁's fall (announced 2026-11-24 [corpus 900265582]) to
刘国中, Hu Qing, Rong Li, 马兴瑞, Wei Xiaodong, 李希, 何立峰, 蔡奇, 黄坤明, 朱忠明, 李政, 陈杰 and
others. Pull what people said, check it against documented ties, and make inferences about
alliances and incentives.

The short answer has four parts.

1. **The list comes from two social-media posts, relayed by 大纪元 on 2026-11-25** [corpus
   900280331]. An X account 王钢蛋, citing an unnamed "内部大佬", wrote that the fall
   "背后牵扯刘国中、李希、何立峰、蔡奇、黄坤明" and that "上海这边，朱忠明、李政、陈杰早就向北京告过他".
   The commentator 蒋罔正 listed seven reasons that add 胡清, 荣丽, 马兴瑞, 魏小东 and 习远平.
   Neither post says on which side the five central names stand. Only the Shanghai three are
   given a role (complainants).
2. **The claims base is thin and concentrated.** 61 claims [corpus]: 43 from 大纪元, 5 看中国,
   4 新唐人, 3 BBC, 2 each VOA, RFA, DW. One pseudonymous source of 大纪元, "梁文江（化名）",
   supplies 20 of the 61 directly and 2 more through 新唐人 and 看中国 relays [corpus].
3. **Documented ties are few.** Beyond membership of the 20th Politburo, which every member
   shares, 陈吉宁 has documented co-tenure with only 陈希 (Tsinghua), 蔡奇 and 王小洪 (Beijing),
   and the Shanghai officials [officials.db; corpus]. There is no documented tie between
   陈吉宁 and 刘国中, 李希, 何立峰, 黄坤明, 丁薛祥 or 李强 other than the Politburo.
4. **The outlets disagree about the one relation that matters most, 蔡奇's.** He is described
   as 陈吉宁's co-recommender, as his partner now at risk, and as the man who brought him down,
   in that order, by sources 25 days apart in the same outlet (section 4).

## 2. The claims base

### 2.1 What is held

Documents on claims sites (`sites.admin_level='foreign_media'`, plus `cdt`, `hk01`) that name
陈吉宁 in title or body, as of 2026-11-29 [corpus]:

| outlet | documents | claims extracted |
|---|---|---|
| 大纪元 epochtimes | 39 | 43 |
| 新唐人 ntdtv | 32 | 4 |
| 看中国 secretchina | 14 | 5 |
| DW | 5 | 2 |
| BBC中文 | 2 | 3 |
| RFA | 2 | 2 |
| VOA | 1 | 2 |
| RTHK | 1 | 0 |
| 联合早报 zaobao | 0 | 0 |
| 端传媒 theinitium | 0 | 0 |
| **total** | **96** | **61** |

Claims were taken where an article asserts a relation between named people (patronage,
faction, who drove the fall, who is next) or makes a checkable prediction. Restatements of
the Xinhua notice were not recorded. 新唐人's 32 documents yield only 4 claims because most
are video transcripts relaying 大纪元's own stories; a relay is recorded once, as a relay.

**Null:** 联合早报 holds 16 stored rows and none mentions 陈吉宁 [corpus]. The batch therefore
has no Singapore or Hong Kong newsroom voice. Two web searches for 联合早报 / 端传媒 / 香港01
coverage (2026-11-29) returned nothing dated after 2026-11-24 [web, not in corpus], so no URL
was ingested. The search index lags the event; a later pass should retry.

### 2.2 Who is speaking

| source_class | claims | meaning |
|---|---|---|
| unnamed_insider | 29 | 化名 / 消息人士 / an account citing 内部大佬 |
| none | 24 | the outlet's own voice, or a commentator asserting without a source |
| named | 8 | an identifiable person: 沈栋 (2), 虞平 (2), 矢板明夫, 曾伟峯, 王智盛 (2) |

[corpus; derived by the verifier]. Of the 8 named claims, only 沈栋's claim 42 rests on stated
first-hand knowledge (a remembered conversation with 陈希); his claim 43 is his own reading. The
other six are named analysts offering analysis. So **one claim in 61 that bears on a relation has a named, first-hand
basis** [inferred from the records' speaker field].

By outlet, the split is sharp: 大纪元 27 unnamed-insider, 14 none, 2 named; BBC 3 none; VOA,
RFA and DW all named analysts [corpus]. The public broadcasters make no insider claims at all
about this case. Their claims are analysis. The insider layer is almost wholly 大纪元's.

Hedging: 27 reported, 12 rumored, 12 speculative, 10 asserted [corpus].

## 3. Resolving the names

| name given | resolved to | status | evidence |
|---|---|---|---|
| Hu Qing | 胡清, 陈吉宁's wife | resolved in the claims texts only | BBC citing 《中国新闻周刊》: "其夫人胡清同样是环境科学背景" [corpus 900280275, outlet text]; 大纪元 [corpus 900283137]. Not searched in PRC documents (two characters; trigram FTS cannot see it) |
| Rong Li | 荣丽, 马兴瑞's wife | **candidate, unverified** | 大纪元 only: "配合查马兴瑞他老婆荣丽" [corpus 900283152, outlet text]. No official text names her |
| Wei Xiaodong | 魏小东, 北京市政协主席 | resolved | "北京市政协党组书记、主席魏小东被查" [corpus 900207059]; his 全国政协委员 status revoked [corpus 900031433] |
| 李政 | 上海市委常委、浦东新区区委书记 (副市长 in 2023) | **candidate, identity inferred** | [corpus 900211412, 12690193]. The post names a Shanghai 李政 without a post; this is the only senior Shanghai official of that name held |
| 陈杰 | 上海市委常委、副市长 | **candidate, identity inferred** | [corpus 900207605, 12695617]. The officials.db 陈杰 (id 2113, 同济 / 教育部 / 哈工大) is a **different person** [officials.db] |
| 朱忠明 | 上海市委副书记、市长 | resolved | [corpus 900284022, 900136712]; not in officials.db |
| Cai Ai | probably 蔡奇 | inferred | no "蔡爱" string in any of the 581 claims-site documents [corpus] |

The remaining names (刘国中, 马兴瑞, 李希, 何立峰, 蔡奇, 黄坤明, 陈希, 丁薛祥, 李强) are
officials.db rows [officials.db]. 何立峰 has 0 career records, so no tie can be computed for
him. A second 陈希 (三亚市长, b.1976) appears in November 2026 appointment notices
[corpus 900262558] and must not be conflated with the former organisation chief.

## 4. Which outlets claim which alignments

### 4.1 陈吉宁 and 陈希 (the Tsinghua tie)

Seven claims say 陈吉宁 was 陈希's protégé or in his network: 大纪元 (claims 2, 7, 25, 35, 44),
看中国 relaying 横河 (31) and BBC in its own voice, "仕途被外界视为获陈希一路提携" (54) [corpus].
BBC frames the fall within the decline of "以原中组部部长陈希为核心的“清华系”官员网络" (53).

Two claims deny it, both from 沈栋, carried by 大纪元: 陈希 told him "大意就是，陈吉宁不是他选的",
and 沈栋 credits 刘延东 instead (42, 43) [corpus 900280315]. The same article prints
蔡慎坤's rebuttal: in 1984 the Tsinghua Youth League secretary "就是陈希" (44).

**Documented:** 陈吉宁 and 陈希 overlapped in the Tsinghua leadership 1998-2008, 123 months
[officials.db]. 陈吉宁's records start in 1998, so the 1984 Youth League link is not covered.
刘延东 shares no organisation key with 陈吉宁 [officials.db]. So co-tenure with 陈希 is
documented; patronage by either is not.

### 4.2 陈吉宁 and 蔡奇 (the conflict)

| date | outlet | source | what is claimed |
|---|---|---|---|
| 2026-10-31 | 大纪元 | 汤明（化名） | 陈吉宁 was recommended by "陈希和蔡奇两个人...主要是陈希" (claim 2) |
| 2026-11-25 | 大纪元 | 蔡慎坤 (X) | 陈吉宁 was "蔡奇在北京市的搭档，清除低端人口的支持者和执行者" (25); his fall "必然连累到陈希和蔡奇" (26) |
| 2026-11-24 | 新唐人 | 陈破空 | the fall "很可能进一步波及政治局常委蔡奇" (47) |
| 2026-11-25 | 大纪元 | 梁文江（化名） | the fall was "由蔡奇、丁薛祥推动，李强配合" (3); "他和蔡奇关系不好。他就是陈希的人" (7) |
| 2026-11-25 | RFA | 曾伟峯 | those staying on will likely be "习的核心圈如蔡奇" (59) |

[corpus]. These are four incompatible positions: patron, partner at risk, adversary, and
safe insider. Two of them come from 大纪元's own pseudonymous sources 25 days apart, and the
outlet prints both without reconciling them.

**Documented:** 陈吉宁 and 蔡奇 led Beijing together 2017-2022 (北京市委, 61 months; 冬奥组委,
57 months) [officials.db], and 63 corpus documents name both [corpus, from
`purges-deputy-national.md` §6], e.g. "蔡奇书记作出了重要批示，陈吉宁代市长做了专题部署"
[corpus 900110206]. The 2017 Beijing campaign that critics call 清除低端人口 is in the corpus
under its official names: "安全隐患大排查、大清理、大整治专项行动" [corpus 900110155] and
疏解整治促提升, with 陈吉宁's speech of 2017-07-19 cited as guidance [corpus 900109812]. The
phrase 低端人口 appears in no official text held, and that 陈吉宁 "executed" the evictions is
蔡慎坤's claim, not a record. **Co-tenure is consistent with all four positions and
discriminates between none of them** [inferred].

### 4.3 李强, 丁薛祥 and the Shanghai committee

梁文江 (大纪元, 2026-11-25/26) gives the fullest account: 陈吉宁's Shanghai funds
"触动了李强、蔡奇等人在上海原有的利益网络" (11); the whole standing committee complained (12);
complaints went to Xi "通过蔡奇和李强这边" (13); Shanghai's officials are "都是李强的人" (14).
大纪元 in its own voice adds "朱忠明被视为李强的旧部" (19).

杜文 (former Inner Mongolia official, X, relayed by 大纪元) says the opposite on money: 陈吉宁
is implicated in "在上海为李强家族谋取经济利益问题" (28). So 李强 is cast both as the injured
party and as the beneficiary [corpus].

**Documented:** 陈吉宁 and 李强 share only the 20th Politburo [officials.db]. 李强's
documented ties run to 蔡奇 (浙江省委 2010-2014), 黄坤明 (浙江省委 2007-2013) and 龚正 (浙江省委
2012-2015; 上海市委 2020-2022) [officials.db]. 朱忠明 is not in officials.db, so the
"李强旧部" claim cannot be checked there. 陈吉宁's documented Shanghai colleagues are 朱忠明
(2024-2026), 陈杰 and 李政 [corpus]. officials.db **misses** 陈吉宁-龚正 (2022-2026) because
龚正's open-ended post began more than five years before the crawl and is capped at two years
[officials.db; `scripts/compute_overlaps.py`]. 丁薛祥 and 李希 overlapped in the Shanghai
standing committee 2011-2013 [officials.db], not with 陈吉宁.

### 4.4 刘国中, 李希, 何立峰, 黄坤明 and 魏小东

These names enter through the social-media layer only.

- 刘国中: 蒋罔正 says the fall involves a 21st-Congress contest "和习远平党内代理人刘国中" (20).
  No outlet says which way it went.
- 李希: 梁文江 says the CCDI secretary "事前甚至不知情" (4). This makes 李希 a bystander, not an
  ally or adversary.
- 何立峰 and 黄坤明: they appear because of 魏小东. 蒋罔正 called 魏小东 the broker of the
  "闽江五虎（蔡奇、黄坤明、何立峰、王小洪、陈希）" (36). Separately, 梁文江 on 2026-11-10 (before
  the fall) said investigators were looking at "何立峰下面那个人" (51) and that 黄坤明 "就不能让他连任"
  (50).
- 魏小东: BBC says he and 陈吉宁 were "同为北京市委常委班子同僚" (55); 蒋罔正 says "陈吉宁涉魏小东案"
  (22); 看中国 (2026-07, before the fall) called 魏小东 "蔡奇的马仔" (32).

**Documented:** none of 刘国中, 李希, 何立峰 or 黄坤明 has a tie to 陈吉宁 except the Politburo
[officials.db]. 魏小东's investigation is documented [corpus 900207059, 900031433]; his
co-tenure with 陈吉宁 is asserted by BBC and absent from officials.db and from the PRC corpus.
The only documented link from 陈吉宁 to the 闽江五虎 list, apart from 蔡奇 and 陈希, is 王小洪
in the Beijing government 2017-2020, 35 months [officials.db]. The documented 蔡奇-黄坤明 and
蔡奇-王小洪 ties are in Zhejiang and Beijing, not Fujian; the Fujian grouping cannot be tested
because 何立峰 has no records [officials.db]. **The step from 魏小东's case to these central
names is a rumour about 魏小东's patrons, not about 陈吉宁** [inferred].

### 4.5 Family

胡清: detained when her husband was (梁文江, 15); won projects when he was environment minister
(16); linked to 荣丽 (蒋罔正, 21) and to 习远平's association (李燕铭, 38) [corpus]. No official
text mentions any relative as of 2026-11-29 [corpus, Xinhua notice 900265582 is one sentence].

### 4.6 Timing claims

| claim | doc date | claimed event | status |
|---|---|---|---|
| 大纪元 / 汤明: called away by 中办 (1) | 2026-10-31 | 2026-10-29 | the investigation followed 24 days after the article; the summons itself is unconfirmed |
| X account Isa: "有很大麻烦，过关应该很难" (48) | 2026-11-25 (retrospective) | post dated 2026-06-03 | outcome confirmed; the 174-day lead rests on a screenshot the corpus does not hold |
| 大包王朝: "半年之内，陈吉宁或进秦城监狱" (39) | 2026-11-25 (retrospective) | post dated 2025-11 | **contradicted on timing**: the fall came about 12 months later |
| VOA / 虞平: the news had "流传几个月" (57) | 2026-11-25 | | conflicts with 梁文江: the arrest was sudden and not preceded by an investigation (4) |

[corpus; `lead_days` per the README]. The earliest **dated, stored** signal is 大纪元's
2026-10-31 article. The two earlier signals exist only as 大纪元's own retrospective
quotations.

## 5. Agreement and conflict, summarised

| relation | agree | conflict | documented co-tenure |
|---|---|---|---|
| 陈希 patron of 陈吉宁 | 大纪元, 看中国, 新唐人, BBC (7 claims) | 沈栋 via 大纪元 (2 claims) | yes, Tsinghua 1998-2008 |
| 蔡奇's role | none | four incompatible positions (4.2) | yes, Beijing 2017-2022 |
| 李强's role | 梁文江 (injured network) | 杜文 (beneficiary) | Politburo only |
| 朱忠明 / 李政 / 陈杰 as complainants | 王钢蛋 only | none | yes, Shanghai |
| 刘国中, 李希, 何立峰, 黄坤明 involved | 王钢蛋, 蒋罔正 | no side given | Politburo only |
| fall was sudden | 梁文江, DW / Merics | VOA / 虞平 | n/a |
| successor-removal motive | VOA (杨建利, 虞平), DW (王智盛), 大纪元 (横河), RFA | 梁文江 (rival coalition), 蔡慎坤 (妄议) are complements, not rivals | n/a |

Two cautions on reading this table [inferred]. First, agreement across 大纪元, 新唐人 and
看中国 is not independent: 新唐人 shares 大纪元's affiliation and both 看中国 and 新唐人 relay
大纪元's stories verbatim (claims 29, 30). Second, the public broadcasters agree with each
other on motive because they interview the same pool of overseas analysts; none reports a
relation from a source inside the system.

## 6. Incentive readings (inference)

Each reading below is ours, assembled from the claims. Each is stated with what would
falsify it. None is endorsed.

**R1. Pre-emptive removal of a perceived successor.** Carried by VOA (杨建利, 虞平), DW (王智盛,
Merics), RFA (程晓农, in passing) and 横河 (writing in 大纪元). The incentive: a leader seeking a fourth term
removes anyone seen as a successor. *Falsified if:* a 1960s-born official is placed in a
visible successor role at the 21st Congress (for example as executive vice premier designate
and the youngest PSC member), or the disposal notice dates the conduct and the case file to
well before 陈吉宁 was talked of as a successor (for example 环保部 years only).

**R2. A rival coalition removed a competitor for a post.** Carried by 梁文江 only: 蔡奇 and
丁薛祥 drove it, 李强 cooperated, and the prize was the executive vice premiership
(claims 3, 6, 8). The incentive: the beneficiaries are the other contenders. *Falsified if:*
朱忠明, 李政 or 陈杰 (cast as complainants) are removed or investigated (F13), or 蔡奇 or
丁薛祥 lose posts before the congress in a way tied to this case, or the investigation
reaches 李强-linked Shanghai officials rather than 陈吉宁's appointees (F2).

**R3. Dismantling the 陈希 Tsinghua network.** Carried by BBC (own voice), 大纪元, 看中国,
新唐人. The incentive: removal of a personnel network that controlled promotions for a decade.
*Falsified if:* 陈希 receives a normal retirement and appears in an honoured role in 2027
(F8 resolves no), or Tsinghua-linked officials not yet named in any case are promoted at the
21st Congress.

**R4. Enforcement of collective decision-making on local party secretaries.** Carried by
梁文江 (陈吉宁 built committees that weakened two mayors). 大纪元 links it to the revised
《中国共产党地方委员会工作条例》 of 2026-11-15; we have not checked that document in the corpus.
*Falsified if:* the disposal notice carries no 民主集中制 / 独断专行 / 一言堂 wording (F4).

**R5. A family-business case of the ordinary kind.** Carried by 梁文江, 蒋罔正, 李燕铭.
*Falsified if:* the disposal notice does not mention relatives (F3). Note 横河's objection
(看中国 relaying him, corpus 900284792): such cases are common and do not by themselves explain removing a
Politburo member, so R5 can be true without explaining the timing.

R1 to R5 are not exclusive. A case can be family business in content and successor removal
in timing. The forecasts are built to separate them where a document will exist to check.

## 7. Pre-registered forecasts

Registered 2026-11-29, before any outcome. Full records, with claim numbers and resolution
rules, are in `forecasts[]` of the data file. An outcome will be added as a dated field;
the prediction text will not be edited.

| id | prediction (outlet) | check by | informative? |
|---|---|---|---|
| F1 | 戴彬彬 investigated or removed as 陕西副省长 (大纪元 / 梁文江) | 2027-05-31 | yes: still listed as 省领导 on 2026-09-23 [corpus 900149748] |
| F2 | 陈吉宁's secretary or the Shanghai 国资委 / 住建 / 金融 head announced under investigation (大纪元 / 梁文江) | 2027-05-31 | yes |
| F3 | the disposal notice mentions relatives (大纪元) | first notice; void after 2027-12-31 | moderate: common in type (a) notices |
| F4 | the notice cites 民主集中制 / 独断专行 (大纪元 / 梁文江) versus 妄议 (蔡慎坤) | first notice | yes, if the notice is substantive |
| F5 | 蔡奇 not re-elected to the 21st PSC (大纪元, 新唐人 say at risk; RFA / 曾伟峯 says retained) | 21st CC first plenum | **only a retention is informative**: 蔡奇 was born 1955 [officials.db] and is 72 in 2027, so the age convention predicts exit |
| F6 | 蔡奇 not elected 国家副主席 (大纪元 / 梁文江) | 2028-03 NPC | weak, same reason |
| F7 | 王沪宁, 石泰峰, 李鸿忠 out of the 21st Politburo (大纪元); 王沪宁 retained (RFA) | 21st CC first plenum | only a pre-congress removal or a retention is informative: all three pass the age convention [recalled birth years] |
| F8 | 陈希 announced under investigation (看中国, 2026-07) | 2027-06-30 | yes |
| F9 | another sitting 20th Politburo member announced under investigation before the 21st Congress (新唐人 / 蔡慎坤) | congress opening | weak: 4 in about 13 months is the base rate |
| F10 | a sitting PSC member removed before the 21st Congress (新唐人 / 蔡慎坤) | congress opening | strong: none since the 18th Congress |
| F11 | 龚正 investigated or removed from 全国人大财经委 (大纪元 / 蔡慎坤) | 2027-06-30 | yes |
| F12 | 何立峰 investigated or out as vice premier (大纪元 / 梁文江) | 2028-03 | yes |
| F13 | none of 朱忠明, 李政, 陈杰 investigated, and 朱忠明 stays 市长 or rises (implied by 王钢蛋) | 2027-06-30 | moderate; direction inferred |
| F14 | 刘国中 enters the 21st PSC (implied by 蒋罔正) | 21st CC first plenum | weak; direction inferred |
| F15 | new PSC members come from 大纪元's 2026-10-26 shortlist | 21st CC first plenum | scored as a share |
| F16 | the next 上海市委书记 is born 1970 or later (梁文江 conditional; DW / 王智盛) | appointment | strong: no 70后 sits on the Politburo |
| F17 | 习远平 announced under investigation (大包王朝) | 2027-12-31 | low prior |

**Scoring rule.** Score per outlet and per source, never pooled (README). A forecast
counts for every outlet listed on its side. A void forecast (no notice published, or the
event does not occur in a checkable form) is excluded, and the exclusions are reported.

## 8. Is the base big enough? (scope)

**For alliance findings: no.** [inferred, from the counts above]

- The insider layer is one outlet and, within it, essentially one pseudonymous source
  (梁文江, 20 of 61 claims), plus 汤明 and a handful of X accounts. An alliance inferred from it
  is an inference from 梁文江.
- Patronage and faction claims are mostly **unresolvable by any official text**: 27 of the 61
  claims are `patron_protege` or `factional`, and no CCDI notice will ever say who recommended
  whom. Only the 17 forecasts can be scored.
- The public broadcasters supply analysis, not relations, so they cannot be scored on
  relational claims at all from this case.

**Sizing.** To estimate one outlet's hit rate within plus or minus 15 percentage points at
95% confidence needs about 43 resolved forecasts for that outlet (1.96 x sqrt(0.25 / n) = 0.15)
[inferred]. This case yields 15 forecasts that list 大纪元, and 3 that list RFA or DW. At the recent rate of one deputy-national case every three or four months
[corpus, `purges-deputy-national.md`], 大纪元 would need roughly three to four more cases of
this size, and most resolutions wait for the 21st Congress (2027) and the 15th NPC (2028). The
public broadcasters would need a different kind of claim, or years. A source-level score for
梁文江 alone is possible sooner, because the claims claimed for him are dated and specific
(F1, F2, F4, F12).

**What would help most:** a non-movement outlet with insider sourcing in the batch (none
today); the ccdi.gov.cn record itself (still blocked from both vantages, CLAUDE.md); and
officials.db career records for the people this case names but the database lacks (朱忠明,
李政, the Shanghai 陈杰, 魏小东, 戴彬彬, 胡海峰, 夏林茂, 陈宇剑, 何立峰, 李干杰).

## 9. What this memo cannot show

- Whether any claim is true. Corroboration is filled only where an official document exists:
  the investigation itself [corpus 900265582]. 1 claim is `confirmed` (the outcome of Isa's
  June post), 1 `contradicted` (大包王朝's timing), 3 `unresolved`, 1 `unchecked`; the other 55
  carry no corroboration record because no official text addresses them.
- 胡清 and 荣丽 in PRC documents. Both are two-character names, invisible to the trigram index;
  a `LIKE` scan over bodies was not run during the nightly window.
- The 2026-11-15 地方委员会工作条例 revision that R4 rests on: claimed by 大纪元, not checked.
- 陈吉宁's 1980s Tsinghua years: officials.db starts his record in 1998.

## Appendix: how to reproduce

    python3 scripts/rnd/claims/verify_claims.py data/claims/chen-jining-2026.json --ssh root@104.236.88.45
    python3 -m pytest tests/test_claims_verifier.py

The claims-site documents were listed with (droplet, read-only):

    SELECT d.id, d.site_key, d.date_published, d.title FROM documents d
    WHERE d.site_key IN (SELECT site_key FROM sites WHERE admin_level='foreign_media')
       OR d.site_key IN ('cdt','hk01');
    -- then filtered in Python for 陈吉宁 / 陳吉寧 in title or body: 96 documents

Co-tenure came from `overlaps` joined to `officials` by `name_cn` for the 37 names in the
data file's scope (27 present, 10 absent), and PRC co-presence from the trigram FTS
(`doc_search MATCH '"<term>"'`, terms of 3+ characters only, foreign_media sites excluded).
