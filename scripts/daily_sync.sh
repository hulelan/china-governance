#!/bin/bash
# Daily crawl + classify + sync pipeline.
# Runs on both local Mac (via launchd) and the NYC droplet (via cron).
# On the droplet (detected via .is_production_droplet) it is the source of
# truth: crawls write to the live DB and Phase 3 publishes in place.
# Sends a detailed Telegram report when done.
#
# Usage:
#   ./scripts/daily_sync.sh          # Run full pipeline
#   ./scripts/daily_sync.sh --crawl  # Crawl only (no classify/sync)
#
# Required env vars: DEEPSEEK_API_KEY
# Optional env vars: TELEGRAM_BOT_TOKEN, TELEGRAM_USER_ID

set -uo pipefail
cd "$(dirname "$0")/.."

# Prevent overlapping runs. A full classification drain can exceed 24h, so the
# next day's cron must NOT start a second pipeline — two classifiers at
# concurrency 2 each = 4 concurrent DeepSeek requests, which silently
# rate-limits (empty responses, not errors). `mkdir` is an atomic lock on every
# POSIX system (works on both the Mac and the Linux droplet, unlike flock).
LOCKDIR="/tmp/china-governance-daily-sync.lock.d"
if ! mkdir "$LOCKDIR" 2>/dev/null; then
    echo "[$(date)] Another daily_sync is already running ($LOCKDIR). Exiting." >&2
    exit 0
fi
trap 'rmdir "$LOCKDIR" 2>/dev/null' EXIT

# Load environment. `set -a` marks every sourced variable for export so child
# processes (the crawlers + classify_documents.py) inherit DEEPSEEK_API_KEY etc.
# Without it, `source .env` only sets shell-local vars and classification fails.
set -a
source .env 2>/dev/null || true
set +a

# macOS doesn't have `timeout` — use gtimeout (from brew coreutils) or a bash fallback
if ! command -v timeout &>/dev/null; then
    if command -v gtimeout &>/dev/null; then
        timeout() { gtimeout "$@"; }
    else
        # Pure bash fallback: run command with a background watchdog
        timeout() {
            local duration="$1"; shift
            "$@" &
            local pid=$!
            ( sleep "$duration" && kill "$pid" 2>/dev/null ) &
            local watchdog=$!
            wait "$pid" 2>/dev/null
            local ret=$?
            kill "$watchdog" 2>/dev/null
            wait "$watchdog" 2>/dev/null
            # Return 124 (like GNU timeout) if the process was killed
            if [ $ret -ne 0 ] && ! kill -0 "$pid" 2>/dev/null; then
                return 124
            fi
            return $ret
        }
    fi
fi

LOGDIR="logs"
mkdir -p "$LOGDIR"
LOG="$LOGDIR/daily-$(date +%Y%m%d-%H%M).log"
HOST=$(hostname -s)
START_TIME=$(date +%s)

# Detect if we're on the dev Mac (vs droplet). Mac hostname is unstable (DHCP),
# so check the OS instead.
IS_MAC=false
if [ "$(uname)" = "Darwin" ]; then
    IS_MAC=true
fi

log() { echo "[$(date +%H:%M:%S)] $1" | tee -a "$LOG"; }

# Auto-update code on remote servers (not on dev Mac)
if [ "$IS_MAC" != "true" ]; then
    git pull --ff-only >> "$LOG" 2>&1 || echo "[$(date +%H:%M:%S)] git pull failed, continuing" >> "$LOG"
fi

send_telegram() {
    if [ -n "${TELEGRAM_BOT_TOKEN:-}" ] && [ -n "${TELEGRAM_USER_ID:-}" ]; then
        local msg="$1"
        # Try Markdown first, fall back to plain text if parsing fails
        local result
        result=$(curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
            -d "chat_id=${TELEGRAM_USER_ID}" \
            -d "text=${msg}" \
            -d "parse_mode=Markdown" 2>&1)
        if echo "$result" | grep -q '"ok":false'; then
            # Markdown failed (underscores, unmatched asterisks, etc.) — send as plain text
            curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
                -d "chat_id=${TELEGRAM_USER_ID}" \
                -d "text=${msg}" \
                > /dev/null 2>&1 || true
        fi
    fi
}

# --- Pre-flight: Save manifest + check for regressions ---
BACKUP_DIR="backups"
mkdir -p "$BACKUP_DIR"
MANIFEST="$BACKUP_DIR/manifest_$(date +%Y%m%d).csv"
PREV_MANIFEST=$(ls -t "$BACKUP_DIR"/manifest_*.csv 2>/dev/null | head -1)
if [ ! -f "$MANIFEST" ]; then
    # Lightweight manifest: id, url, site_key, body_length (~1MB for 116k docs)
    sqlite3 -csv documents.db \
        "SELECT id, url, site_key, LENGTH(COALESCE(body_text_cn,'')) FROM documents ORDER BY id" \
        > "$MANIFEST" 2>/dev/null
    log "Manifest: $MANIFEST ($(wc -l < "$MANIFEST") docs)"
    # Compare against previous manifest
    if [ -n "$PREV_MANIFEST" ] && [ "$PREV_MANIFEST" != "$MANIFEST" ]; then
        PREV_COUNT=$(wc -l < "$PREV_MANIFEST")
        CURR_COUNT=$(wc -l < "$MANIFEST")
        if [ "$CURR_COUNT" -lt "$PREV_COUNT" ]; then
            LOST=$((PREV_COUNT - CURR_COUNT))
            log "  WARNING: $LOST documents disappeared since $(basename "$PREV_MANIFEST")"
        fi
    fi
    # Keep last 14 days of manifests (tiny files)
    find "$BACKUP_DIR" -name "manifest_*.csv" -mtime +14 -delete 2>/dev/null || true
fi

# Snapshot doc count before crawl
DOC_COUNT_BEFORE=$(sqlite3 documents.db 'SELECT COUNT(*) FROM documents' 2>/dev/null || echo 0)
CLASSIFIED_BEFORE=$(sqlite3 documents.db "SELECT COUNT(*) FROM documents WHERE classified_at != '' AND classified_at IS NOT NULL" 2>/dev/null || echo 0)

log "=== Daily sync started on $HOST ==="
log "Starting state: $DOC_COUNT_BEFORE docs, $CLASSIFIED_BEFORE classified"

# Track per-crawler results
CRAWL_RESULTS=""
CRAWL_ERRORS=""
CRAWL_OK=0
CRAWL_FAIL=0

CRAWLER_TIMEOUT=1800  # 30 minutes per crawler (prevents pipeline stalls)
# Short cap for the measured zero-yield walkers. `docs/working/nightly-phase1-timing.md`
# found Phase 1 runs 240-271 min/night and that 15 crawlers whose MEDIAN new-doc yield is
# zero account for 196 of those minutes. A 30-min cap on a source that produces nothing
# just means a hung host quietly eats 30 min, so those run under this cap instead.
CRAWLER_TIMEOUT_SHORT=600

# run_crawler_t <timeout_seconds> <name> <cmd...> — run_crawler is this with the default.
run_crawler_t() {
    local t="$1"
    shift
    local name="$1"
    shift
    local before=$(sqlite3 documents.db 'SELECT COUNT(*) FROM documents' 2>/dev/null || echo 0)
    log "  Crawling $name..."
    if timeout "$t" "$@" >> "$LOG" 2>&1; then
        local after=$(sqlite3 documents.db 'SELECT COUNT(*) FROM documents' 2>/dev/null || echo 0)
        local new=$((after - before))
        CRAWL_RESULTS="${CRAWL_RESULTS}✅ ${name}: +${new} docs\n"
        CRAWL_OK=$((CRAWL_OK + 1))
    else
        local exit_code=$?
        local after=$(sqlite3 documents.db 'SELECT COUNT(*) FROM documents' 2>/dev/null || echo 0)
        local new=$((after - before))
        if [ "$exit_code" -eq 124 ]; then
            CRAWL_RESULTS="${CRAWL_RESULTS}⏰ ${name}: +${new} docs (timeout after ${t}s)\n"
        else
            CRAWL_RESULTS="${CRAWL_RESULTS}⚠️ ${name}: +${new} docs (errors)\n"
        fi
        CRAWL_ERRORS="${CRAWL_ERRORS}${name}: $(tail -5 "$LOG" | grep -i 'error\|fail\|timeout' | head -2)\n"
        CRAWL_FAIL=$((CRAWL_FAIL + 1))
    fi
}

run_crawler() { run_crawler_t "$CRAWLER_TIMEOUT" "$@"; }

# run_weekly <dow 1-7> <name> <cmd...> — for sources whose measured median nightly yield is
# zero and whose ten-night total is 0-13 documents. Each gets its own weekday so no single
# night absorbs the whole set. Worst-case recency loss is 6 days, on sources that publish
# well under one document per day. Central ministries (gov/ndrc/mof/mee/cac/...) stay NIGHTLY
# even where their yield is low, because the product is a daily tracker and central recency
# is the thing it sells; their cost is better cut by an early exit than by cadence.
run_weekly() {
    local dow="$1"
    shift
    if [ "$(date -u +%u)" = "$dow" ]; then
        run_crawler_t "$CRAWLER_TIMEOUT" "$@"
    else
        log "  Skipping $1 (weekly, runs on UTC weekday $dow)"
    fi
}

# run_weekly_t <dow 1-7> <timeout_seconds> <name> <cmd...> — run_weekly with its own cap,
# for the low-yield sites scheduled 2026-11-30 (a 30-min default cap on a site whose
# measured run is 10 s only lets a hung host eat 30 min).
run_weekly_t() {
    local dow="$1"
    local t="$2"
    shift 2
    if [ "$(date -u +%u)" = "$dow" ]; then
        run_crawler_t "$t" "$@"
    else
        log "  Skipping $1 (weekly, runs on UTC weekday $dow)"
    fi
}

# --- Phase 1: Crawl all sources ---
log "Phase 1: Crawling..."

run_crawler "gkmlpt (40+ sites)" python3 -m crawlers.gkmlpt --sync

# Central ministries stay nightly (daily-tracker recency). `sic` and `ipc_court` are the two
# measured zero-yield members of this list, so they move to a weekly slot.
for crawler in gov ndrc mof mee cac nda samr mofcom spp csrc chinatax pbc; do
    run_crawler "$crawler" python3 -m crawlers.$crawler
done
run_weekly 2 "sic" python3 -m crawlers.sic
run_weekly 3 "ipc_court" python3 -m crawlers.ipc_court
# moe (added 2026-11-25): the crawler existed, worked, and was in no line of this file, so
# the site sat at its April hand-run. Weekly, not nightly: it re-walks ~200 search-result
# pages each run and its newest held document in the one section ever crawled is April.
run_weekly 1 "moe" python3 -m crawlers.moe

# Sites the section registry marked "not scheduled" (2026-11-30): crawlers that work and
# that no line of this file ran. Low-yield, so weekly and short-capped. Measured listing
# runs from the droplet, 2026-11-30 (a held night costs about the listing):
#   amr 7 s · cast 8 s · cass 14 s · isc 37 s (research institutes, govcms)
#   sz_gazette (this + last year, list-only) 628 s for 430 rows, 34 connection resets on
#   www.sz.gov.cn · govmirror (2023+, list-only) 33 s for 870 rows
# The ones left off on purpose carry their reason in tests/test_section_registry.py.
for site in amr cast cass isc; do
    run_weekly_t 3 600 "govcms ($site, weekly)" python3 -m crawlers.govcms --site $site
done
run_weekly_t 2 1200 "sz_gazette (this + last year)" \
    python3 -m crawlers.sz_gazette --year "$(( $(date -u +%Y) - 1 ))-$(date -u +%Y)"
run_weekly_t 4 600 "govmirror (mohurd/mca/mnr/nhc via the gov.cn library)" \
    python3 -m crawlers.govmirror
# chinalawtranslate is NOT scheduled: every category request answered Cloudflare 520 from
# the droplet on 2026-11-30 (66 of 66; 0 posts in 108 s) while the bare posts endpoint
# answered 200. Reason in tests/test_section_registry.py.

# TRS WCM central bodies (recordset dialect — see crawlers/trs.py)
for site in nhsa nrta; do
    run_crawler "trs ($site)" python3 -m crawlers.trs --site $site
done

# Generic gov t-date list crawlers (central ministries + provinces — see crawlers/govcms.py)
# mfa + nea added 2026-11-25: both were CONFIGURED in govcms.SITES and never listed
# here, so they were crawled by nobody (mfa sat at 153 docs, nea at 2). The section
# registry (Phase 2c, /admin/sections) now flags any such site as "not scheduled".
# cnipa + dangyuan added 2026-11-30 (configured, never scheduled; listing runs 3 s and 8 s).
for site in mwr nbs mva mct mara mot cppcc jilin fujian hunan shenyang shandong jinan chinapeace liaoning xizang ningxia qingdao sasac tc260 cas cnao nsfc mem moj spc qstheory cma ncha natcm safe nfsra nia sfa spb caac sastind cnsa saac qinghai neac xinjiang mfa nea cnipa dangyuan; do
    run_crawler "govcms ($site)" python3 -m crawlers.govcms --site $site
done
# Provincial departments (tagged group=dept in SITES) — crawled as one group so
# this stays clean as the dept tier scales across provinces.
run_crawler "govcms (dept group)" python3 -m crawlers.govcms --group dept
# City tier (ReConnect Tier-B reachable-new prefecture cities, tagged group=city).
run_crawler "govcms (city group)" python3 -m crawlers.govcms --group city
# City tier batch 2 (reachable-uncrawled from the 421-URL map; homepage-seed, group=city2).
run_crawler "govcms (city2 group)" python3 -m crawlers.govcms --group city2
# City tier batch 3 (static deep-list big-city portals: snow/docymd/public/article/pcon
# dialects behind JS menus —西安/无锡/朝阳/湛江/芜湖…). --deep walks N.html/index_N pagination.
run_crawler "govcms (city3 group)" python3 -m crawlers.govcms --group city3 --deep --workers 4
# Feedback institutions (人大 议案建议办理, 政协 提案, provincial 人大; group=feedback). These are
# the bottom-up-channel sources from docs/research/bottom-up-channel.md.
run_crawler "govcms (feedback group)" python3 -m crawlers.govcms --group feedback
# Press sections (新闻发布会 / 新闻发布 / 发布稿) of sub-national sites, crawled INTO the
# sites their own crawlers own (crawlers/press.py; audit docs/working/press-sections-all-sites.md).
# Page 0 of each column only. Provinces + big cities nightly; provincial departments, other
# cities and districts weekly (press columns publish a few items a month).
run_crawler_t 900 "press (provinces + big cities)" python3 -m crawlers.press --tier 1,2
run_weekly_t 5 900 "press (depts, cities, districts)" python3 -m crawlers.press --tier 3,4,5
# 全国人大 法律草案征求意见 (added 2026-11-30): a JSON API, open drafts + the newest page of
# closed ones, with comment counts. ~6 requests on a held night.
run_crawler_t 300 "npc_flcaw (draft-law comment record)" python3 -m crawlers.npc_flcaw

for crawler in beijing shanghai jiangsu suzhou heilongjiang; do
    run_crawler "$crawler" python3 -m crawlers.$crawler
done
# Measured zero-yield full-walkers (see nightly-phase1-timing.md §4 item 6), one weekday each.
run_weekly 4 "chongqing" python3 -m crawlers.chongqing
run_weekly 5 "wuhan" python3 -m crawlers.wuhan

# Research institutions
run_crawler "tsinghua_aiig" python3 -m crawlers.tsinghua_aiig

run_crawler "sz_invest (9 sections)" python3 -m crawlers.sz_invest

# Media / tech news crawlers
for crawler in 36kr latepost ifeng xinhua people stdaily elsewhere qbitai; do
    run_crawler "$crawler" python3 -m crawlers.$crawler
done

# Guancha runs in --deep mode to pick up section pages + columnists
run_crawler "guancha" python3 -m crawlers.guancha --deep

# Financial / business press (2026-11-05). finmedia iterates its own site registry,
# so each call covers a whole tier — 7 sites across two crawler slots, not seven.
# Split by tier on purpose: a tier-2 site going bad (huxiu occasionally times out on
# TLS) must not eat the tier-1 budget, and run_crawler_t isolates each timeout.
# --max-docs 150 per site bounds it: these are daily-publishing outlets, so a cap
# well above their daily output keeps the nightly incremental (the url-dedup check
# makes a re-run cheap) while refusing to turn into an unbounded archive walk.
# 600s cap, not the 1800s default: Phase 1 already runs 240-271 min for ~250 new
# documents (docs/working/nightly-phase1-timing.md) and a new source should not add
# to that budget on the strength of a guess. Measured first run: 784 documents in
# 16 min across tier 1, which is the walk from EMPTY; a nightly diff is far smaller.
# caixin (tier 3) is deliberately excluded — it yields only a paywall lede.
# --nightly (2026-11-25) caps each site at its OWN nightly_cap from the registry
# (150 unless stated) instead of one --max-docs for the tier: yicai now reads the
# paginated getlatest stream (~500 items/day, tickers dropped by denylist) and is
# capped at 400, which one shared number could not express. Tier 1 gets 1200s for
# that reason; the walk is ~2s a document.
run_crawler_t 1200 "finmedia tier 1 (ce, jjckb, yicai)" \
    python3 -m crawlers.finmedia --tier 1 --nightly
# Tier 2 gets 1200s: tmtpost now reads its 快讯 API (~300 flashes a day, tickers
# dropped, cap 200) and its pages take ~2s each.
run_crawler_t 1200 "finmedia tier 2" \
    python3 -m crawlers.finmedia --tier 2 --nightly
# Structural outlets (2026-11-25, crawlers/finmedia_outlets.py): outlets the research
# briefs cited and the corpus missed, as recurring channel crawls. One slot per tier
# so a slow outlet cannot eat another tier's budget. Expected NEW documents a night,
# counted per publication day from each site's own lists on 2026-11-25 (the registry
# docstring has the table):
#   tier 4  state/party channels   cnr ~45, cctv ~40, gmw ~40, bjd ~45, cqn ~10,
#           jschina ~48, chinanews ~140                   (~370/night; cap sum 660)
#   tier 5  filtered firehoses     sina ~110 of ~650 roll items, ithome ~14 of ~250,
#           nbd ~110                                      (~235/night; cap sum 310)
#   tier 6  rthk ~55, szhgh ~15, tc609 <1 a week          (~70/night;  cap sum 170)
# About 675 documents a night in all, plus yicai's ~350 above: this roughly
# quadruples Phase 1's nightly intake, on purpose, and is ~25 min of wall time.
# The caps bind on the FIRST run only (each list page also carries days-old items);
# the one-time backfill belongs in a separate --db (see CLAUDE.md), not here.
run_crawler_t 1500 "finmedia tier 4 (央广/央视/光明网/北京日报/质量报/江苏网/中新网)" \
    python3 -m crawlers.finmedia --tier 4 --nightly
run_crawler_t 900 "finmedia tier 5 (新浪财经/IT之家 filtered, 每经)" \
    python3 -m crawlers.finmedia --tier 5 --nightly
run_crawler_t 600 "finmedia tier 6 (RTHK/TC609/红歌会)" \
    python3 -m crawlers.finmedia --tier 6 --nightly
# Overseas CLAIMS-ONLY sources (2026-11-25, crawlers/claims_outlets.py): RFA, VOA, BBC,
# DW, 看中国, 大纪元, 新唐人, 联合早报, 端传媒 (teaser), elite-politics channels only, <= 30
# docs each. admin_level 'foreign_media', ontology leaf media_foreign_claims, relation
# claims=outlet_attributed: claims attributed to the outlet, never government documents.
run_crawler_t 900 "finmedia tier 7 (overseas claims sources)" \
    python3 -m crawlers.finmedia --tier 7 --nightly
# Party-theory journals and CASS (2026-11-12, crawlers/theory.py): 求是 issues, 红旗文稿,
# 学习时报, 光明日报 theory pages, 人民论坛, 中国社会科学网. --recent reads only the newest
# issue lists / list pages / 3 days of e-paper; held URLs are skipped.
run_crawler_t 900 "theory (求是/红旗文稿/学习时报/光明理论/人民论坛/社科网, recent)" \
    python3 -m crawlers.theory --recent --max-docs 200
# 爱思想 is tier 3 (by name only): a ~40-request quota means 3 s spacing and 90 s
# cool-downs, so its newest 150 ids take ~8-10 min and get their own cap.
run_crawler_t 900 "aisixiang 爱思想 (newest 150 ids)" \
    python3 -m crawlers.theory --site aisixiang --recent
# Location-specific crawlers
if [ "$IS_MAC" = "true" ]; then
    # These gkmlpt sites are unreachable from the Singapore droplet
    for site in gd huizhou yangjiang; do
        run_crawler "gkmlpt ($site)" python3 -m crawlers.gkmlpt --site $site
    done
    # These are slow/partial from US but still fetch some data (droplet assumed down)
    for crawler in miit most zhejiang hangzhou; do
        run_crawler "$crawler" python3 -m crawlers.$crawler
    done
else
    # Droplet (NYC). MEASURED 2026-10-07 (`docs/working/nightly-phase1-timing.md`):
    #   zhejiang  — 1800s cap hit 7 of 11 nights, ZERO new rows in 11 nights. Nothing
    #               paginates from a US IP, so this is 30 min/night of pure waste. Kept as a
    #               weekly short-capped reachability probe: if the host ever opens up from
    #               this vantage we find out within a week, and it costs 10 min not 210.
    #               The real fix is the HK/residential vantage (user-gated).
    #   most, hangzhou — zero median yield, moved to their own weekdays.
    #   miit      — stays nightly; it is a central ministry and the body gap there is an
    #               anti-bot problem (5,383 stubs), not a cadence problem.
    run_crawler "miit" python3 -m crawlers.miit
    run_weekly 6 "most" python3 -m crawlers.most
    run_weekly 7 "hangzhou" python3 -m crawlers.hangzhou
    if [ "$(date -u +%u)" = "1" ]; then
        run_crawler_t "$CRAWLER_TIMEOUT_SHORT" "zhejiang (weekly probe)" python3 -m crawlers.zhejiang
    else
        log "  Skipping zhejiang (weekly probe, UTC Monday; blocked from NYC)"
    fi
fi

DOC_COUNT_AFTER_CRAWL=$(sqlite3 documents.db 'SELECT COUNT(*) FROM documents' 2>/dev/null || echo 0)
NEW_DOCS=$((DOC_COUNT_AFTER_CRAWL - DOC_COUNT_BEFORE))

log "Phase 1 done. $DOC_COUNT_AFTER_CRAWL total docs (+$NEW_DOCS new)"

# --- Phase 1b: Body backfill (scoring moved to Phase 2b, after citations built) ---
log "Phase 1b: Body backfill from saved HTML..."
timeout 600 python3 scripts/backfill_from_html.py >> "$LOG" 2>&1 || log "  backfill_from_html had errors"

if [ "${1:-}" = "--crawl" ]; then
    log "=== Crawl-only mode, stopping ==="
    # Still send report for crawl-only
    ELAPSED=$(( $(date +%s) - START_TIME ))
    REPORT="🕷 *Crawl Report* ($HOST)
━━━━━━━━━━━━━━━━━━
📊 *Results:* +$NEW_DOCS new docs
📁 *Total:* $DOC_COUNT_AFTER_CRAWL docs
⏱ *Duration:* $((ELAPSED / 60))m $((ELAPSED % 60))s
✅ *OK:* $CRAWL_OK crawlers
$([ $CRAWL_FAIL -gt 0 ] && echo "⚠️ *Failed:* $CRAWL_FAIL crawlers")

*Per crawler:*
$(echo -e "$CRAWL_RESULTS")$([ -n "$CRAWL_ERRORS" ] && echo -e "\n*Errors:*\n$CRAWL_ERRORS")"
    send_telegram "$REPORT"
    exit 0
fi

# --- Phase 2: Classify new docs ---
CLASSIFIED_NEW=0
CLASSIFY_ERRORS=0
if [ -n "${DEEPSEEK_API_KEY:-}" ]; then
    UNCLASSIFIED=$(sqlite3 documents.db "SELECT COUNT(*) FROM documents WHERE classified_at = '' OR classified_at IS NULL" 2>/dev/null || echo 0)
    if [ "$UNCLASSIFIED" -gt 0 ]; then
        log "Phase 2: Classifying $UNCLASSIFIED unclassified docs..."
        CLASSIFY_OUTPUT=$(python3 scripts/classify_documents.py --concurrency 2 2>&1 | tee -a "$LOG")
        # Extract counts from output: "Done: X/Y classified, Z errors"
        CLASSIFIED_NEW=$(echo "$CLASSIFY_OUTPUT" | grep -o 'Done: [0-9,]*' | grep -o '[0-9,]*' | tr -d ',' || echo 0)
        CLASSIFY_ERRORS=$(echo "$CLASSIFY_OUTPUT" | grep -o '[0-9,]* errors' | grep -o '[0-9,]*' | tr -d ',' || echo 0)
    else
        log "Phase 2: No new docs to classify"
    fi
else
    log "Phase 2: SKIPPED (no DEEPSEEK_API_KEY)"
fi

CLASSIFIED_AFTER=$(sqlite3 documents.db "SELECT COUNT(*) FROM documents WHERE classified_at != '' AND classified_at IS NOT NULL" 2>/dev/null || echo 0)
NEWLY_CLASSIFIED=$((CLASSIFIED_AFTER - CLASSIFIED_BEFORE))

# --- Phase 2b: Rebuild citations, then score (must run AFTER classification) ---
# extract_citations rebuilds the citations table from body text (regex 文号 + 《》)
# AND the LLM references_json column that Phase 2 just filled. compute_scores'
# citation_rank then reads the fresh table. CPU-only, no API cost. This is what
# keeps Policy Trace / Network / "cited by" current with new docs.
# NOTE: extract_citations' named/LLM resolution is O(docs × titles); at ~200k docs
# a full rebuild takes ~1.5-2h, so the timeout must be generous or the rebuild is
# killed before it saves (leaving citations/citation_rank stale). See the
# "citations rebuild too slow" open question — the real fix is to index the title
# matching so this drops back to minutes.
log "Phase 2b: Rebuilding citations table (formal + named + LLM refs)..."
timeout 10800 python3 scripts/rnd/citations/extract_citations.py >> "$LOG" 2>&1 || log "  extract_citations had errors"

log "Phase 2b: Algorithmic scoring (citation_rank, algo_doc_type, ai_relevance)..."
timeout 1800 python3 scripts/compute_scores.py >> "$LOG" 2>&1 || log "  compute_scores had errors"

log "Phase 2b: Topic tagging (topics_algo, 29 policy categories)..."
timeout 900 python3 scripts/compute_topics.py >> "$LOG" 2>&1 || log "  compute_topics had errors"

# Issuer parsing (doc_issuers: 文号/masthead -> signing agencies, Q7 joint issuance).
# FULL rebuild every night (not --since-days) so parser fixes propagate to old rows;
# measured ~4 min for ~268k docs, one transaction. Pure CPU, no API cost.
log "Phase 2b: Rebuilding doc_issuers (issuer_parser)..."
timeout 900 nice -n 19 python3 scripts/rnd/classification/issuer_parser.py >> "$LOG" 2>&1 || log "  issuer_parser had errors"

# Per-document identity side table (corpus-lessons.md A1–A5: admin_level_doc,
# instrument_id, genre, date_quality, lead_issuer). Reads `doc_issuers` (above) and
# `algo_doc_type` (compute_scores), so it runs LAST in Phase 2b; build_diffusion_events
# (Phase 2c) joins it. Full rebuild, one transaction; measured 37s for ~321k docs.
# --force: the script refuses to write while the nightly lock exists, and this run
# IS the lock holder.
log "Phase 2b: Rebuilding doc_identity (per-document level / instrument / genre)..."
timeout 600 nice -n 19 python3 scripts/build_doc_identity.py --force >> "$LOG" 2>&1 || log "  build_doc_identity had errors"
# instrument_succession (corpus-lessons A2b): instrument -> successor edges (stated repeal,
# revised edition, renamed, pilot -> national). Reads doc_identity, so it runs right after
# it. Full rebuild, ~70s, tiny write (one transaction of ~13k rows).
log "Phase 2b: Rebuilding instrument_succession..."
timeout 600 nice -n 19 python3 scripts/build_instrument_succession.py --write --force >> "$LOG" 2>&1 || log "  build_instrument_succession had errors"

# --- Phase 2c: Refresh the BM25 (word-segmented) search index -----------------
# doc_search (trigram) is trigger-maintained, but doc_search_seg (jieba words, the
# BM25 relevance path) segments in Python so it CAN'T be a SQL trigger — it needs a
# periodic rebuild. Runs here (after all writers, before the Phase 3 checkpoint) so
# it's a clean write-window (no crawl/classify writer → no 'database is locked') and
# Phase 3's wal_checkpoint(TRUNCATE) flushes it. Incremental: only new doc ids, cheap
# most nights (~seconds); a from-scratch build is ~40 min (bounded by the timeout).
log "Phase 2c: Refreshing BM25 segmented search index (doc_search_seg)..."
timeout 3600 nice -n 19 python3 scripts/build_search_index_seg.py >> "$LOG" 2>&1 || log "  build_search_index_seg had errors"

# Precompute per-site counts so get_sites (the /browse nav) is O(sites) not a 74s
# scan of body_text_cn overflow. Same clean write-window rationale as the BM25 build.
# Also ensures idx_documents_classify_main. See docs/working/perf-diagnosis.md.
log "Phase 2c: Rebuilding site_stats (per-site doc/body/docnum counts)..."
timeout 600 python3 scripts/build_site_stats.py >> "$LOG" 2>&1 || log "  build_site_stats had errors"

# Section registry for /admin/sections: every crawler's CONFIGURED sections (read from
# the crawler code, not a hand table) joined to per-section doc / body / newest-date
# counts, plus which sites this script never runs. One header-only table scan and two
# covering-index reads; measured 96 s cold on the droplet (2026-11-25).
log "Phase 2c: Rebuilding section_registry (configured sections vs held)..."
timeout 600 nice -n 19 python3 scripts/build_section_registry.py --write >> "$LOG" 2>&1 || log "  build_section_registry had errors"

# Section DISCOVERY (weekly, Sundays): the columns each central site / provincial portal
# shows in its own navigation that no crawler declares (scripts/discover_sections.py).
# ~100 homepages + up to 3 landings each, 6 workers, ~4 min measured 2026-11-30; capped
# at 1500 s of starts by --budget and 1800 s by run_weekly. It writes ONLY its own
# section_discovery table, in one short transaction at the end.
run_weekly 7 "section discovery (site navigation vs declared sections)" \
    nice -n 19 python3 scripts/discover_sections.py --write --budget 1500 --workers 6 --show 0

# Daily policy tracker data layer (docs/research/daily-tracker-concept.md). Two
# precomputed tables, rebuilt from scratch each night (both idempotent DELETE+INSERT):
#   1. diffusion_events — the auto-matcher: each sub-national doc → the central
#      instrument it implements (citation / title_reissue / topic_genre) + lag. MUST
#      run after Phase 2b: it reads the fresh `citations` table, `topics_algo` and
#      `doc_identity` (level / instrument pooling / genre).
#      Full rebuild measured 30s wall / 350MB RSS on the droplet (2026-10-01,
#      ~320k docs, 28,880 events) — timeout is ~30x headroom.
#   2. tracker_weekly — per (topic, ISO week, admin_level) new-doc + cascade counts
#      the tracker view reads instantly (same precompute pattern as site_stats).
#      Reads diffusion_events, so it runs second. Measured 4s / 34MB (44.5k rows).
log "Phase 2c: Rebuilding diffusion_events (tracker auto-matcher)..."
timeout 900 nice -n 19 python3 scripts/rnd/analysis/build_diffusion_events.py --write >> "$LOG" 2>&1 || log "  build_diffusion_events had errors"

log "Phase 2c: Rebuilding tracker_weekly (per-topic weekly rollup)..."
timeout 300 nice -n 19 python3 scripts/build_tracker_rollup.py >> "$LOG" 2>&1 || log "  build_tracker_rollup had errors"

# 3. discourse_weekly — concept x speaker-type x ISO week counts for /discourse
#    (docs/research/global-discourse-map.md). Streams bodies in Python, one write at
#    the end. Measured 65-121s / 124MB full rebuild on the droplet (2026-11-12).
log "Phase 2c: Rebuilding discourse_weekly (concept x speaker tracker)..."
timeout 600 nice -n 19 python3 scripts/build_discourse_weekly.py >> "$LOG" 2>&1 || log "  build_discourse_weekly had errors"

# --- Phase 2d: Validate the rebuilt analytical tables (corpus-lessons.md B5) ---
# Read-only regression test of the corpus's known-good facts (boost-consumption
# cascade lags, 城乡规划法 inbound band, AI+ source gate, proxy-target guards, table
# sizes, top-of-rank genre). Runs AFTER every Phase 2b/2c writer and BEFORE Phase 3
# so a regression is caught on the night it lands. A FAIL does NOT abort the
# publish (fresh data with one bad fact still beats stale data) — it is logged
# line-by-line and flagged in the Telegram report. Indexed queries, <1s.
log "Phase 2d: Validating cascades / analytical tables..."
VALIDATION_OK=true
VALIDATION_FAILS=""
VALIDATION_OUT=$(timeout 120 python3 scripts/validate_cascades.py 2>&1)
VALIDATION_RC=$?
echo "$VALIDATION_OUT" >> "$LOG"
if [ "$VALIDATION_RC" -ne 0 ]; then
    VALIDATION_OK=false
    VALIDATION_FAILS=$(echo "$VALIDATION_OUT" | grep '^FAIL' | sed 's/^FAIL  //; s/:.*//' | paste -sd ',' -)
    echo "$VALIDATION_OUT" | grep '^FAIL\|^VALIDATION' | while IFS= read -r line; do log "  $line"; done
    [ -z "$VALIDATION_FAILS" ] && VALIDATION_FAILS="validate_cascades exited $VALIDATION_RC"
else
    log "  $(echo "$VALIDATION_OUT" | grep '^VALIDATION' || echo 'validation passed')"
fi

# --- Phase 3: Publish the DB to the live web app ---
# Two modes:
#   (a) Production droplet (marker file present): the web app reads THIS very
#       documents.db, so there is nothing to rsync. Just checkpoint the WAL so
#       readers see all committed data, stamp a new cache generation, restart
#       and re-warm. Rsyncing to self would corrupt the file — never do it.
#   (b) Dev Mac (no marker): push the DB up to the droplet as before.
PUBLISH_OK=false
REMOTE_COUNT=""
DROPLET_IP="104.236.88.45"
if [ -f .is_production_droplet ]; then
    log "Phase 3: Publishing locally (production droplet)..."
    sqlite3 documents.db "PRAGMA wal_checkpoint(TRUNCATE);" >> "$LOG" 2>&1 || true
    [ -f officials.db ] && sqlite3 officials.db "PRAGMA wal_checkpoint(TRUNCATE);" >> "$LOG" 2>&1 || true
    # New publish = new cache generation. The web app's page cache
    # (web/services/pubcache.py) is keyed to this file's mtime and shared across
    # both workers on disk, so touching it is what makes tonight's data visible on
    # the cached pages (dashboard, chain, tracker, lens, ...). Manual lever too.
    touch .publish_stamp
    systemctl restart chinagovernance >> "$LOG" 2>&1 || true
    # Warm-up: compute every cached page ONCE so no visitor pays the cold build
    # (measured 2026-11-25: /dashboard 13s, /chain 8s, /lens 9s on a first hit).
    # The cache is shared, so one request per URL warms both workers.
    timeout 900 python3 scripts/warm_web_cache.py --base http://localhost:8001 >> "$LOG" 2>&1 \
        || log "  warm_web_cache had errors"
    log "  Warm-up done"
    REMOTE_COUNT=$(sqlite3 documents.db "SELECT COUNT(*) FROM documents" 2>/dev/null || echo "?")
    log "  Published: $REMOTE_COUNT docs (web app restarted)"
    PUBLISH_OK=true
elif ssh -o ConnectTimeout=5 -o BatchMode=yes root@$DROPLET_IP true 2>/dev/null; then
    log "Phase 3: Rsyncing DB to droplet ($DROPLET_IP)..."
    # Checkpoint WAL so all data is in the main DB file before rsync
    sqlite3 documents.db "PRAGMA wal_checkpoint(TRUNCATE);" >> "$LOG" 2>&1 || true
    # Also checkpoint officials.db if present
    [ -f officials.db ] && sqlite3 officials.db "PRAGMA wal_checkpoint(TRUNCATE);" >> "$LOG" 2>&1 || true
    [ -f officials.db ] && rsync -az officials.db root@$DROPLET_IP:/root/china-governance/officials.db >> "$LOG" 2>&1 || true
    if rsync -az documents.db root@$DROPLET_IP:/root/china-governance/documents.db >> "$LOG" 2>&1; then
        # Restart the web app to pick up new data
        ssh root@$DROPLET_IP 'systemctl restart chinagovernance' >> "$LOG" 2>&1 || true
        REMOTE_COUNT=$(ssh root@$DROPLET_IP 'sqlite3 /root/china-governance/documents.db "SELECT COUNT(*) FROM documents"' 2>/dev/null || echo "?")
        log "  Synced: $REMOTE_COUNT docs on droplet"
        PUBLISH_OK=true
    else
        log "  ERROR: rsync failed"
    fi
else
    log "Phase 3: SKIPPED (droplet unreachable)"
fi

# Weekly VACUUM to reclaim space (droplet only, Sundays)
if [ "$(date +%u)" = "7" ] && [ "$IS_MAC" != "true" ]; then
    log "Weekly VACUUM..."
    sqlite3 documents.db "VACUUM;" >> "$LOG" 2>&1 || true
fi

# --- Phase 3c: Off-droplet backup to DigitalOcean Spaces ---
# Runs AFTER publish so it snapshots the just-checkpointed DB. VACUUM INTO gives a
# consistent copy; the script gzips + uploads documents.db + officials.db and prunes
# to 7 daily / 4 weekly. Needs SPACES_KEY/SPACES_SECRET (already in .env). Skipped if
# creds are absent, so a Mac run without them is a no-op, not a failure.
BACKUP_OK=false
if [ -n "$SPACES_KEY" ] && [ -n "$SPACES_SECRET" ]; then
    log "Phase 3c: Backing up DB to Spaces..."
    if timeout 7200 python3 scripts/backup_db.py >> "$LOG" 2>&1; then
        BACKUP_OK=true
    else
        log "  backup_db had errors"
    fi
else
    log "Phase 3c: SKIPPED (SPACES_KEY/SPACES_SECRET not set)"
fi

# --- Phase 4: Generate report ---
ELAPSED=$(( $(date +%s) - START_TIME ))
DOC_COUNT_FINAL=$(sqlite3 documents.db 'SELECT COUNT(*) FROM documents' 2>/dev/null || echo 0)

# Get importance breakdown
HIGH=$(sqlite3 documents.db "SELECT COUNT(*) FROM documents WHERE importance = 'high'" 2>/dev/null || echo "?")
MEDIUM=$(sqlite3 documents.db "SELECT COUNT(*) FROM documents WHERE importance = 'medium'" 2>/dev/null || echo "?")
LOW=$(sqlite3 documents.db "SELECT COUNT(*) FROM documents WHERE importance = 'low'" 2>/dev/null || echo "?")

# Get per-site new doc counts (top 5 sites with most new docs today)
TOP_SITES=$(sqlite3 documents.db "SELECT site_key || ': ' || COUNT(*) FROM documents WHERE date(crawl_timestamp) = date('now') GROUP BY site_key ORDER BY COUNT(*) DESC LIMIT 5" 2>/dev/null || echo "")

# Get sample new docs with links (up to 10, prioritize high importance)
SAMPLE_DOCS=$(sqlite3 documents.db "
    SELECT id, title_en, title, importance, url FROM documents
    WHERE date(crawl_timestamp) = date('now')
    ORDER BY
        CASE importance WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
        date_written DESC
    LIMIT 10
" 2>/dev/null || echo "")

# Format sample docs with links
SAMPLE_LINES=""
if [ -n "$SAMPLE_DOCS" ]; then
    while IFS='|' read -r doc_id title_en title importance url; do
        # Use English title if available, else Chinese (truncated)
        display_title="${title_en:-${title}}"
        display_title="${display_title:0:60}"
        # Importance emoji
        case "$importance" in
            high)   imp="🔴" ;;
            medium) imp="🟡" ;;
            *)      imp="⚪" ;;
        esac
        SAMPLE_LINES="${SAMPLE_LINES}${imp} [${display_title}](https://www.chinagovernance.com/document/${doc_id})
   ↳ [source](${url})
"
    done <<< "$SAMPLE_DOCS"
fi

REPORT="📋 *Daily Sync Report* ($HOST)
━━━━━━━━━━━━━━━━━━
⏱ *Duration:* $((ELAPSED / 60))m $((ELAPSED % 60))s

📥 *Crawling:*
• New docs: +$NEW_DOCS
• Crawlers OK: $CRAWL_OK | Failed: $CRAWL_FAIL
$(echo -e "$CRAWL_RESULTS")
🤖 *Classification:*
• Newly classified: +$NEWLY_CLASSIFIED
• Classification errors: ${CLASSIFY_ERRORS:-0}
• Total classified: $CLASSIFIED_AFTER / $DOC_COUNT_FINAL

🗄 *Database:*
• SQLite total: $DOC_COUNT_FINAL docs
• Droplet: ${REMOTE_COUNT:-?} docs (published: $PUBLISH_OK)
• Backup → Spaces: $BACKUP_OK
• 🔴 High: $HIGH | 🟡 Medium: $MEDIUM | ⚪ Low: $LOW

🧪 *Validation:* $([ "$VALIDATION_OK" = "true" ] && echo "PASS" || echo "FAIL ($(echo "$VALIDATION_FAILS" | tr ',' '\n' | grep -c .)) — $VALIDATION_FAILS")
$([ -n "$TOP_SITES" ] && echo "
📍 *Top sites today:*
$TOP_SITES")$([ -n "$SAMPLE_LINES" ] && echo "
📄 *New docs:*
$SAMPLE_LINES")$([ -n "$CRAWL_ERRORS" ] && echo "
❗ *Errors:*
$(echo -e "$CRAWL_ERRORS")")
📁 Log: $LOG"

send_telegram "$REPORT"
log "=== Daily sync complete ==="
log "Report sent to Telegram"
