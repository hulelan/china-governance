"""
全国人大 法律草案征求意见 (npc.gov.cn/flcaw/) crawler: the public-comment record of
every draft law the NPC Standing Committee has put out for comment.

The /flcaw/ page is a jQuery shell; its rows come from a JSON API under the same
path (found 2026-11-30 from flcaw/assets/api/*.js, section triage):

    GET /flcaw/flca-list?flag=<0|1>&type=0&page=N&per_page=M
        flag 0 = drafts open for comment now, 1 = closed (394 on 2026-11-30)
        rows: flxxId, flxxmc (title), ksrq / jsrq (comment window),
              gzyj (comments received), gzrs (people who commented)
    GET /flcaw/flca/<flxxId>/flcasm/
        casmmc (title of the explanation) + casmnr (its HTML): the 草案说明 /
        修改情况的汇报 that accompanies the draft. This is the stored BODY.

The draft TEXT itself is not stored: /flca/<id>/flmls/ returns only a chapter/article
TREE (labels and node ids), and each article would be one more request per node.

What a row carries that no other source does: the comment window and the number of
comments and commenters, in `relation` as
`flcaw=<id>;window=<start>..<end>;comments=<n>;commenters=<n>`. The row's date is the
window's opening day. Stored under site_key `npc_dbgz` (the NPC feedback-channel site),
classify_main_name 法律草案征求意见.

Usage:
    python -m crawlers.npc_flcaw                    # open drafts + newest closed page
    python -m crawlers.npc_flcaw --all --db X.db    # every closed draft (backfill)
    python -m crawlers.npc_flcaw --list-only
"""
import argparse
import html as H
import json
import re
import time

from crawlers.base import fetch, init_db, log, next_id, show_stats, store_document, store_site

SITE_KEY = "npc_dbgz"
API = "http://www.npc.gov.cn/flcaw"
LABEL = "法律草案征求意见"
UA = {"User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")}
PER_PAGE = 50


def _cfg():
    from crawlers.govcms import SITES
    return SITES[SITE_KEY]


def list_url(flag, page, per_page=PER_PAGE):
    return f"{API}/flca-list?flag={flag}&type=0&page={page}&per_page={per_page}"


def doc_url(flxx_id):
    return f"{API}/userIndex.html?lid={flxx_id}"


def html_text(fragment):
    """The explanation is Word-pasted HTML: one <p> per paragraph."""
    t = re.sub(r"<br\s*/?>|</p>|</div>", "\n", fragment or "")
    t = H.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ").replace("　", " ")
    return "\n".join(ln.strip() for ln in t.split("\n") if ln.strip())


def row_record(row, explanation):
    """API row + its flcasm/ payload -> the store_document dict (minus id). Pure."""
    start, end = (row.get("ksrq") or "")[:10], (row.get("jsrq") or "")[:10]
    body = html_text((explanation or {}).get("casmnr"))
    head = ((explanation or {}).get("casmmc") or "").strip()
    if body and head and not body.startswith(head):
        body = head + "\n" + body
    return {
        "title": (row.get("flxxmc") or "").strip(),
        "date_published": start,
        "body_text_cn": body,
        "url": doc_url(row["flxxId"]),
        "classify_main_name": LABEL,
        "publisher": "全国人大常委会法制工作委员会",
        "relation": (f"flcaw={row['flxxId']};window={start}..{end};"
                     f"comments={row.get('gzyj') or 0};commenters={row.get('gzrs') or 0}"),
        "admin_level": "central",
    }


def _get_json(url):
    return json.loads(fetch(url, headers=UA))


def crawl(conn, flags=(0, 1), max_pages=1, fetch_bodies=True):
    store_site(conn, SITE_KEY, _cfg())
    stored = 0
    for flag in flags:
        page, total_pages = 1, 1
        while page <= min(max_pages, total_pages):
            try:
                d = _get_json(list_url(flag, page))
            except Exception as e:
                log.warning(f"[flcaw] flag={flag} page {page}: {e}")
                break
            rows = d.get("rows") or []
            total_pages = -(-int(d.get("total") or 0) // PER_PAGE)
            new = 0
            for row in rows:
                if not row.get("flxxId"):
                    continue
                url = doc_url(row["flxxId"])
                if conn.execute("SELECT 1 FROM documents WHERE url=? AND url != ''", (url,)).fetchone():
                    continue
                new += 1
                expl = None
                if fetch_bodies:
                    try:
                        expl = _get_json(f"{API}/flca/{row['flxxId']}/flcasm/")
                    except Exception as e:
                        log.warning(f"  flcasm {row['flxxId']}: {e}")
                    time.sleep(0.5)
                rec = row_record(row, expl)
                rec["id"] = next_id(conn)
                store_document(conn, SITE_KEY, rec)
                stored += 1
            conn.commit()
            log.info(f"[flcaw] flag={flag} page {page}/{total_pages}: {len(rows)} rows, {new} new")
            if flag == 1 and new == 0:
                break
            page += 1
    log.info(f"[flcaw] done: {stored} new drafts")
    return stored


def main():
    ap = argparse.ArgumentParser(description="全国人大 法律草案征求意见 (flcaw) crawler")
    ap.add_argument("--all", action="store_true", help="walk every closed-draft page (backfill)")
    ap.add_argument("--max-pages", type=int, default=1, help="closed-draft pages of 50 (default 1)")
    ap.add_argument("--list-only", action="store_true", help="metadata only, skip 草案说明")
    ap.add_argument("--db")
    args = ap.parse_args()
    conn = init_db(args.db) if args.db else init_db()
    crawl(conn, max_pages=10_000 if args.all else args.max_pages, fetch_bodies=not args.list_only)
    show_stats(conn)


if __name__ == "__main__":
    main()
