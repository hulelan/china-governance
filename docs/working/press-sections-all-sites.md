# Press-release sections of every sub-national site

Built 2026-11-30. Vantage: the droplet (NYC). Companion to `press-conference-coverage.md`,
which did the same for the 55 central bodies. Table: `press-sections-all-sites.csv`
(one row per site, 451 rows).

**Definition used.** A press section is a 新闻发布会 / 发布会实录 / 新闻发布 / 新闻稿 /
新闻发布稿 / 权威发布 / 新闻发言人 column. Generic 工作动态 / 政务动态 / 部门动态 / 图片新闻 /
要闻 columns are not; where the audit saw one it is listed in `other_news` with its
article-link count as a rough volume (323 of 451 sites have at least one), and none was added.

## Method

1. **Machine pass** (`scripts/rnd/discovery/press_section_audit.py`, generalized from the central
   audit): every site a crawler declares at `provincial`, `municipal`, `district` or `department`
   level (`build_section_registry.collect`, 451 sites). Homepage first; when it names no press
   column, up to four landings one hop down (网站地图 / 站点地图 first, then 新闻中心 / 政务公开 /
   政民互动 ...). A link labelled only "更多>" counts when its PATH names a press column (武汉's only
   homepage link to `/zwgk/xwfbh/` is "查看更多>"). Each candidate was then run through
   `probe_section.probe`: the govcms lister's row count, rows already held, and the body length of
   the newest two articles. Two passes: pass 1 (homepage + 3 landings, 8 workers), pass 2 on the
   297 sites pass 1 left at "no press link" or "homepage unreachable", with the sitemap hop and the
   "更多" rule added (6 workers). Pass 2 found 22 columns pass 1 missed: 13 through a sitemap,
   8 through a "更多" link, 1 through another landing.
2. **Hand pass** on every province portal and big city that the machine pass could not settle,
   and on every candidate before it was added: `python3 -m crawlers.press --probe` (page 0 through
   the entry's filters, newest three bodies, titles). Titles were read: a column labelled
   新闻发布会 that holds 党委学习 and 推进会 reports was rejected as generic news.
3. `*.cq.gov.cn` (41 Chongqing sites) was not fetched: every host in the zone times out from the
   droplet since 2026-09 (the govcms zone breaker exists for it).

"Already crawled" means every row the column lists on page 0 is already in `documents.db`.

## Totals

| outcome | sites |
|---|---:|
| audited | 451 |
| press column found | 137 |
| already crawled (all page-0 rows held) | 11 |
| **added** (`crawlers/press.py` entries) | **55** |
| rejected, list yields no rows (script-rendered, JSON API, mini-sites, footer-only, HTTP error) | 44 |
| rejected, bodies under ~500 chars (video / photo / attachment pages) | 14 |
| rejected, column is generic news / stale / reposts | 11 |
| duplicate site key (suzhou_ah = suzhou, sz_invest = sz) | 2 |
| blocked (41 cq.gov.cn zone, 45 homepage timeout / refused, 6 stub homepages) | 92 |
| no press column found (homepage + 4 landings incl. sitemap) | 222 |

"No press column found" is a finding about what the audit could see, not proof of absence: a
portal whose nav is script-rendered shows the audit nothing. For the four province portals in that
state the sitemap was read by hand (below).

## Per tier

Tiers are the order the work was done in (`press_section_audit.tier_of`).

| tier | sites | found | added | already | rejected | blocked | none found |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 province portal | 21 | 11 | 6 | 0 | 5 | 6 | 4 |
| 2 big city (17 GD cities + 深圳/武汉/南京/苏州) | 22 | 13 | 9 | 0 | 4 | 7 | 2 |
| 3 provincial department | 182 | 26 | 14 | 0 | 12 | 40 | 116 |
| 4 other city | 165 | 72 | 20 | 10 | 40 | 32 | 61 |
| 5 district / city bureau | 61 | 15 | 6 | 1 | 8 | 7 | 39 |

(Tier 4 also holds the two duplicate keys. 北京 and 上海 are tier 1; their bureaus `bjb_*` /
`shb_*` are tier 4.)

### Tier 1, every province portal

| site | press column | result |
|---|---|---|
| bj 北京 | 市政府新闻发布会 `/shipin/szfxwfbh/` | **added**: rows are `/shipin/Interviewlive/<n>.html` (new `link_re` dialect), transcript in `#interviewTextList` (`body_re`); 9 rows, 11-13k chars |
| sh 上海 | 市政府新闻发布会 `/nw9819/` | **added**: conference rows are `/nw9822/`; the page also lists 发言人简介 `/nw9824/` in the same dialect (`include`) |
| js 江苏 | 新闻发布会 `/col/col47209/` | **added**: transcripts `/art_46548_` only (the column also reprints 新华日报 coverage); rows titled "图文实录>>" take the page's ArticleTitle |
| hunan 湖南 | 新闻发布会 `/hnszf/hdjl/xwfbhhd/xwfbh.html` | **added**: 5 rows; the 往期回顾 archive `/wqhg/` is script-rendered |
| liaoning 辽宁 | 新闻发布会 `/web/spzb/2026nxwfbh/` | **added**: 17 rows, 5-7k chars. The path carries the YEAR: a 2027 entry is owed |
| xinjiang 新疆 | 新闻发布 `/xinjiang/xwfb/` | **added**: 11 of 11 page-0 rows already held incidentally via govcms `/xinjiang/zwgk/zw.shtml`; the entry makes it a declared section |
| gd 广东 | 新闻发布会 `/hdjl/xwfbh/` | rejected: rows not in the HTML (only three footer links) |
| tianjin 天津 | 新闻发布会 `/sy/xwfbh/` | rejected: script-rendered, 0 rows |
| hlj 黑龙江 | 新闻发布会 `/hlj/c108472/fbhlist.shtml` | rejected: rows from a JSON POST API (`getOverList`) |
| jilin 吉林 | 新闻发布会 / 政策吹风会 `/szfzt/xwfb/xwfbh/<year>/<slug>/` | rejected: one mini-site per conference, no list page |
| shandong 山东 | 新闻发布会 (`/vipchat1/` interview platform) | rejected: script-rendered |
| fujian, ningxia, xizang | none | sitemap read by hand: only 数据发布 / 信息发布 |
| qinghai | none | homepage is a 青海新闻网 feed, no sitemap link |
| cq | (zone) | blocked: cq.gov.cn times out |
| hainan, guizhou, hebei, sichuan, zj | (homepage) | blocked: homepage times out from the droplet |

So of 21 province portals, 11 show a press column, 6 are now crawled, 5 need a dialect or walker
(all in `data/known_missing_sections.yaml`), and 6 cannot be reached from the droplet at all.

### Tier 2, the big cities

| site | press column | result |
|---|---|---|
| gz 广州 | `/zt/gzsrmzfxwfbh/` (rows under `/xw/xwfbh/content/`) | **added**, pages `index_2.html` on |
| sz 深圳 | 新闻发言人 新闻发布稿 `/cn/xxgk/xwfyr/xwtg/` | **added** (图文实录 5-10k chars) |
| suzhou 苏州 | 新闻发布会 `/szsrmzf/xwfbh/xwfbh.shtml` | **added** (4 of 11 already held) |
| jiangmen, heyuan, jieyang, shantou, shanwei, zhanjiang | 新闻发布会 (`/…/xwfbh/index.html`, post_ dialect) | **added**, `page_start: 2` (the GD city CMS pages from `index_2.html`) |
| wuhan 武汉 | 新闻发布会 `/zwgk/xwfbh/` | rejected: every recent row is a 视频丨 page with 0 chars of text. Its list is written by `document.writeln`, which `crawlers.press` can now read (`script_rows`) |
| zhongshan 中山 | 新闻发布网络平台 `zsxwfbt.zs.gov.cn` | rejected: script-rendered |
| yunfu 云浮 | 新闻发布会 `/hdjl/xwfbh/` | rejected: bodies 90-141 chars |
| maoming 茂名 | 新闻发布会 (hdjlpt platform) | rejected: HTTP error |
| shaoguan, zhuhai | none | none found (zhuhai shows only a 政务微博 发布厅) |
| huizhou, yangjiang, chaozhou, dongguan, foshan, zhaoqing | (homepage) | blocked (the gkmlpt `KNOWN_BROKEN` sites) |
| nanjing 南京 | (homepage) | blocked: 618-byte stub |

### Tiers 3-5, what was added

Provincial departments: fj_fgw, fj_sthjt, gdct, gdwjw (newest 2024-12), gdii (在线访谈 incl.
新闻发布会), gdstats (经济形势新闻发布会 新闻稿), hn_zrzyt, js_mzt, js_sthjt, js_kxjst, js_scjgj,
jsrd (江苏人大 新闻发布), xz_sft, xz_ylbzj. Cities: ahsz, bjb_jtw, bynr, hbqj, huangshi, jcgov,
lasa, linzhi, liuzhou, quanzhou, sm, tianmen, wuxi, xjkz, xlgl, yinchuan, xjyl, huaihua,
taizhou_js, tongliao. Districts: szd_zjg, szd_wujiang, wxd_binhu, wxd_jiangyin, wxd_yixing,
wxd_xinwu. Already crawled before this branch (all page-0 rows held): bjb_sthjj, changchun,
dandong, fuxin, hegang, luan, shuozhou_c2, suizhou, wuhu, yushu, whd_wuchang.

### Ranked list: found, reachable, not read (the next work)

The 36 columns whose list renders 0 rows to the govcms lister, by tier. Each needs either a
`link_re` (article URLs in no govcms dialect), `script_rows`, or an API walker; the CSV has the URL.

* **tier 3** (6): gdczt / gdny / gdzjst (all the Guangdong `hdjlpt` interaction platform: one
  walker would read all three, and maoming's), gdmz 新闻发言人, js_jtyst (Hanweb jpage
  `/col/colN/`, dataproxy.jsp), sd_gxt (same).
* **tier 4** (28): ankang, baoshan, changde, changzhou, dingxi, ganzhou, heihe, hh, huaian,
  jiyuan, liaoyuan, linyi, lvliang, lyg, panjin, pds, pingliang, qj, shenyang, shuozhou,
  tl, xa (西安), xinxiang, yancheng, yingkou, zhangye, zhengzhou (郑州 `/conference/`), zhoukou.
* **tier 5** (2): szd_sipac (苏州工业园区), szgm (光明 科学城之声).

Highest value first: xa, zhengzhou, shenyang (provincial capitals / sub-provincial cities), then
the Guangdong `hdjlpt` platform (four sites, one walker), then the Hanweb jpage pair.

## What `crawlers/press.py` is

A registry, `PRESS_SITES`, of press columns crawled INTO the site key their own crawler owns
(`gz` stays `gkmlpt`, `sh` stays `shanghai`). Listing, bodies and dates are govcms's, behind its
zone breaker. `BORROWS_SITES = True` makes `build_section_registry.collect` declare each column on
its site without making `press` the site's module (so `/admin/sections` keeps the site's schedule
from its own crawler, and a gkmlpt site keeps "sections unknown" for its own structure). The site
row is created only when absent (gkmlpt keeps its `sid` there). Per-entry options: `link_re`,
`body_re`, `script_rows`, `include`, `exclude_title`, `page_start`. Footer links listed in the
row dialect (关于本网, 版权声明 ...) are dropped for every entry.

Nightly: `--tier 1,2` (900 s cap). Weekly, Friday: `--tier 3,4,5` (900 s cap).

## Backfill (scratch DBs, not merged)

Under `/mnt/cg_work/press_all/`, from the checkout at `/mnt/cg_work/press_all/code`, with
`SKIP_RAW_HTML=1`. Each DB was seeded with the live corpus's URLs for its sites
(`crawl_timestamp='seed'`, empty body) so only new rows were stored; `merge_db.py` skips every URL
the target holds. Caps: `--limit 300` new docs per entry for tiers 1-2 (`--deep --max-pages 15`),
`--limit 200` for tiers 3-5 (`--deep --max-pages 10`). Most columns are shallower than the cap.

| file | entries | new rows | with body | dates | URLs the live DB already holds |
|---|---|---:|---:|---|---:|
| `press_t12.db` | tiers 1-2 (14 sites) | 816 | 809 | 2020-12 to 2026-11 | 4 (stored by the nightly meanwhile; merge skips them) |
| `press_t345.db` | tiers 3-5, first 32 | 1,360 | 1,351 | 2008-07 to 2026-11 | 0 |
| `press_t345b.db` | tiers 3-5, the 8 added from pass 2 | 251 | 238 | 2019-10 to 2026-10 | 0 |

Per site (new / with body): gz 299/299 (the 15-page cap bound it), jieyang 221, shantou 75/74,
shanwei 55, zhanjiang 50, jiangmen 35, liaoning 16, heyuan 12, suzhou 11/5, sz 11, bj 9, sh 9,
js 8, hunan 5; bjb_jtw 200 (the 200 cap bound it), jcgov 169, quanzhou 165, hbqj 131, tongliao
129, huangshi 110, bynr 91, fj_sthjt 72, sm 46, jsrd 45, fj_fgw 44, xz_sft 30, gdct 30, js_sthjt
29, taizhou_js 22/10, js_scjgj 21, xjyl 20, gdstats 20, wxd_binhu 20, js_kxjst 18, js_mzt 18,
wxd_xinwu 18, linzhi 17, liuzhou 16, huaihua 15/14, szd_zjg 15, yinchuan 13, gdii 12, lasa
11/3, wuxi 9, szd_wujiang 8, xjkz 8, wxd_jiangyin 7, ahsz 6, xlgl 6, wxd_yixing 6/5, gdwjw 5,
xz_ylbzj 5, hn_zrzyt 2, tianmen 2. xinjiang 0 (all held).

Bodiless rows are real: 苏州's `/xwfbsl/` (发布实录) pages are 8 KB shells with no transcript text,
and 拉萨 / 泰州 mix video pages into the column. In tiers 1-2 only the Guangdong cities walked past
page 0 (`index_2.html` on); bj, sh, js, hunan, suzhou and liaoning have script pagers, so their
backfill is page 0 (5-16 rows each) and their archives are still owed.
