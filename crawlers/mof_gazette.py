"""财政部文告 (MOF gazette) 2024+ compendium splitter: one issue PDF -> one row per document.

Until 2023 every gazette issue was a page of links to per-document HTML, which
`crawlers.mof.crawl_wengao_archive` walks back to 2000. From 2024 each issue is ONE
compendium PDF (`./YYYYMM/P0….pdf`) and nothing else, so the walker found ~28 issues
and stored 0 documents (`data/known_missing_sections.yaml`, mof 财政文告). This module
splits each PDF into the documents it contains.

THE ISSUE'S OWN 目录 IS THE IDENTIFIER. Each issue prints a table of contents: title,
文号 and printed start page per document. The splitter parses that 目录 and then finds
each listed document IN ORDER in the body text; a document's text runs from its own
start to the next one's. Nothing is split on a heuristic boundary alone (CLAUDE.md, "A
heuristic standing in for evidence"). An issue is REFUSED (logged loudly, nothing
stored) when:
  * no 目录 is found, or it parses to 0 entries, or an entry has no title;
  * any 目录 entry cannot be located in the body, or the locations are not in order
    (so the split count can never differ from the 目录 count without a refusal);
  * the 目录 gives a printed page for an entry and the document is found on another
    printed page (when the page offset is measurable from the running headers/footers);
  * a split document's body is implausibly short.

Two layouts exist, both handled by the same parser:
  * 2024-2025: full-width digits, the 文号 and the page number `（３）` on their own
    lines under the title, an English CONTENTS page, a running footer
    `· N ·` + 中华人民共和国财政部文告 / the issue date (two-digit page numbers come out
    as two single-digit lines in REVERSED order, so the page offset is measured on
    pages 1-9 only).
  * 2026: half-width, `（财教〔2026〕83 号）.....（2）` inline, and a running HEADER
    `N` / `2026年第6期（总第348期）` / 中华人民共和国财政部文告. The 2026 text layer
    also prints every article label twice (`第一条` alone, then `第一条` + text), a
    margin-label artifact that is folded here.

Five issues (2024 第7/8/11期, 2025 第10/11期) have NO text layer at all: every glyph
is a vector outline (Founder PDFGenerator). Their text comes from Apple Vision OCR run
on a Mac (`scripts/rnd/ocr/ocr_pdf_vision.py`) and passed in with `--text-dir`; those
rows carry `text=ocr_vision` in `relation`. With no OCR text an outline-only issue is
refused with reason `no_text_layer`.

Row shape: site_key `mof`, url `<issue pdf url>#doc=<n>`, title and 文号 from the
目录, date_written/date_published from the DOCUMENT's own date line (never the issue
date; a month-only date lands on day 01), body = that document's text, relation
`issue=<year>-<no>;doc=<n>;of=<count>;issue_date=…;pdf_posted=…;text=layer|ocr_vision`.
A document already held under its own MOF page (same 文号 with a similar title, or the
same title) is skipped and counted, never double-stored.

Usage:
    python3 -m crawlers.mof --gazette-split --years 2024-2026 --db X.db \
        [--pdf-dir DIR] [--text-dir DIR] [--ref-db documents.db] [--dry-run]
"""
from __future__ import annotations

import difflib
import os
import re
import sqlite3
import time
import unicodedata
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin

from crawlers.base import REQUEST_DELAY, USER_AGENT, fetch, log, next_id, store_document, store_site

WENGAO_INDEX = "https://www.mof.gov.cn/gkml/caizhengwengao/"
SECTION_LABEL = "财政文告"

CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8,
          "九": 9, "十": 10, "十一": 11, "十二": 12}

# --------------------------------------------------------------------------- text

_PUA = re.compile(r"[\ue000-\uf8ff]")
_WS = re.compile(r"[\s\u3000\u2002\u2003]+")
_PUA_MAP = {0xE010: ".", 0xE10B: "'", 0xE011: "-"}
# Dot leaders in a 目录 line: ……, ⋯⋯, ....., •••, and mixes (OCR).
_LEADER = re.compile(r"[.…⋯•·．]{2,}[.…⋯•·．\s]*")
# Characters ignored when matching a 目录 title against the body: whitespace, list
# separators the 目录 prints between joint issuers but the body replaces with spacing,
# and the running-footer dots.
_IGNORE = set("、，,·•．.")

WENHAO_CORE = (
    r"(?:"
    r"[〔\[【](?:19|20)\d{2}[〕\]】]\d+号"          # 财建〔2025〕35号
    r"|公告(?:19|20)\d{2}年第\d+号"                 # 财政部 税务总局公告2026年第11号
    r"|令第\d+号"                                   # 中华人民共和国财政部令第114号
    r")"
)
# A whole 目录 line that IS a 文号 (after spaces are removed), optionally in parens.
_WENHAO_LINE = re.compile(r"^\(?([^()]{0,40}?" + WENHAO_CORE + r")\)?$")
_PAGE_TOKEN = re.compile(r"[:：]?\((\d{1,3})\)$")
_LEADER_CHARS = ".…⋯•·．"
# A 文号 split over two 目录 lines: the next line starts with its tail, or this one
# ends with an opened bracket / 公告+year.
_WENHAO_TAIL = re.compile(r"^(?:年第\d+号|第\d+号|\d+号|〔|〕)")
_WENHAO_OPEN = re.compile(r"(?:[〔\[【](?:19|20)?\d{0,2}|公告(?:19|20)\d{2}年?|[〔\[【](?:19|20)\d{2}[〕\]】])$")
# A title line that ENDS with its 文号. The title ends at its genre word (the LAST one
# before the 文号, so `…办法》的通知` splits after 通知, and `…的公告` + `财政部 税务总局
# 公告2024年第16号` splits after the first 公告).
_GENRE = r"(?:通知|公告|函|决定|意见|批复|办法|规定|细则|规则|方案|报告|决议|答复|令)"
_TITLE_THEN_WENHAO = re.compile(
    r"^(.+" + _GENRE + r")([一-鿿]{1,30}?" + WENHAO_CORE + r")$")
_DATE_FULL = re.compile(r"((?:19|20)\d{2})年(\d{1,2})月(\d{1,2})日")
_DATE_MONTH = re.compile(r"((?:19|20)\d{2})年(\d{1,2})月")
_ARTICLE_LABEL = re.compile(r"^第[一二三四五六七八九十百零〇]+条$")
_MASTHEAD = "中华人民共和国财政部文告"
_ISSUE_HDR = re.compile(r"\d{4}年第\d+期\(总第\d+期\)")


def nfkc(s: str) -> str:
    """NFKC (full-width digits/letters/brackets -> half-width), PUA glyphs dropped."""
    return _PUA.sub("", unicodedata.normalize("NFKC", s))


def squash(s: str) -> str:
    """Remove all whitespace (incl. ideographic and en/em spaces)."""
    return _WS.sub("", s)


def norm_key(s: str) -> str:
    """The matching key: NFKC, no whitespace, no list separators."""
    return "".join(c for c in squash(nfkc(s)) if c not in _IGNORE)


def norm_wenhao(s: str) -> str:
    """Canonical 文号: NFKC, no spaces, year brackets folded to 〔〕."""
    s = squash(nfkc(s))
    s = re.sub(r"[\[【(（]((?:19|20)\d{2})[\]】)）]", r"〔\1〕", s)
    return s


def split_pages(text: str) -> list[str]:
    """Split a `<<<PAGE i>>>`-marked text dump (OCR cache) into page strings."""
    parts = re.split(r"^<<<PAGE \d+>>>\s*$", text, flags=re.M)
    return [p for p in parts[1:]] if len(parts) > 1 else [text]


# ------------------------------------------------------------------------ 目录 (TOC)

@dataclass
class TocEntry:
    title: str
    wenhao: str = ""
    page: int | None = None


def _is_latin_page(page: str) -> bool:
    t = nfkc(page)
    latin = sum(c.isascii() and c.isalpha() for c in t)
    cjk = sum("一" <= c <= "鿿" for c in t)
    return latin > 2 * cjk


def _is_toc_title_line(line: str) -> bool:
    return squash(nfkc(line)) in ("目录",)


def find_toc(pages: list[str]) -> tuple[list[str], int] | None:
    """Return (目录 lines, index of the last front-matter page) or None.

    The 目录 starts after the line reading 目录 and continues onto following pages
    while they are 目录 continuations (a dot-leader run, no CONTENTS); English
    CONTENTS pages after it are front matter too.
    """
    start = None
    for i, p in enumerate(pages):
        lines = p.split("\n")
        for j, ln in enumerate(lines):
            if _is_toc_title_line(ln):
                start = (i, j)
                break
        if start:
            break
    if not start:
        return None
    i0, j0 = start
    toc_lines = pages[i0].split("\n")[j0 + 1:]
    last = i0
    for i in range(i0 + 1, len(pages)):
        p = nfkc(pages[i])
        if "CONTENTS" in p or "GAZETTE" in p or _is_latin_page(pages[i]):
            last = i
            continue
        if _LEADER.search(p) and not _DATE_FULL.search(squash(p)):
            if last == i - 1 and "CONTENTS" not in nfkc(pages[last]):
                toc_lines += clean_page(pages[i], set())[0]   # drop the running header
                last = i
                continue
        break
    return toc_lines, last


def parse_toc(lines: list[str]) -> list[TocEntry]:
    """Parse 目录 lines into entries (title, 文号, printed page).

    An entry closes at its 文号 line (2024-25: title lines, then 文号, then page) or at
    a page token when no 文号 came after the title (a 令 lists 令第N号 FIRST, then the
    title, then the page). A page token after a closed entry attaches to it.
    """
    entries: list[TocEntry] = []
    cur_title: list[str] = []
    cur_wenhao = ""

    def close(page=None):
        nonlocal cur_title, cur_wenhao
        entries.append(TocEntry("".join(cur_title), cur_wenhao, page))
        cur_title, cur_wenhao = [], ""

    norm: list[str] = []
    for raw in lines:
        ln = squash(nfkc(raw))
        if not ln or ln == _MASTHEAD or _ISSUE_HDR.search(ln) or ln == "财政部办公厅":
            continue
        # OCR breaks a 文号 across lines (`…公告2024` / `年第16号(9)`): rejoin.
        if norm and (_WENHAO_TAIL.match(ln) or _WENHAO_OPEN.search(norm[-1])):
            norm[-1] += ln
            continue
        norm.append(ln)

    for ln in norm:
        ln = _LEADER.sub("", ln)
        page = None
        m = _PAGE_TOKEN.search(ln)
        if m:
            page = int(m.group(1))
            ln = ln[: m.start()]
        ln = _LEADER.sub("", ln).rstrip(_LEADER_CHARS).strip("：:")
        if not ln:
            if page is None:
                continue
            if cur_title:
                close(page)
            elif entries and entries[-1].page is None:
                entries[-1].page = page
            continue
        # OCR joins a title's last line with its 文号: `…的函财办会〔2024〕25号`.
        # Checked BEFORE the whole-line 文号, whose lazy issuer prefix would
        # otherwise swallow `意见的函` as part of the 文号.
        tm = _TITLE_THEN_WENHAO.match(ln)
        if tm and not cur_wenhao:
            cur_title.append(tm.group(1))
            cur_wenhao = tm.group(2)
            close(page)
            continue
        wm = _WENHAO_LINE.match(ln)
        if wm:
            if cur_title:
                cur_wenhao = wm.group(1)
                close(page)
            else:
                cur_wenhao = wm.group(1)     # 令第N号 precedes its title
            continue
        cur_title.append(ln)
        if page is not None:
            close(page)
    if cur_title:
        close()
    return entries


# --------------------------------------------------------------------- body chrome

def _chrome_line(ln: str, footer_dates: set[str]) -> bool:
    s = squash(nfkc(ln))
    if not s:
        return True
    if s in (_MASTHEAD, "·", "•") or s in footer_dates:
        return True
    if _ISSUE_HDR.fullmatch(s):
        return True
    if re.fullmatch(r"[·•.．\-]*\d{1,3}[·•.．\-]*", s):
        return True
    return False


def _footer_dates(pages: list[str]) -> set[str]:
    """Date-only lines that recur at page edges = the issue date running footer."""
    c = Counter()
    for p in pages:
        ls = [squash(nfkc(x)) for x in p.split("\n") if squash(nfkc(x))]
        for s in ls[:6] + ls[-4:]:
            if _DATE_FULL.fullmatch(s):
                c[s] += 1
    return {d for d, n in c.items() if n >= 2}


def _anchor_line(s: str, footer_dates: set[str]) -> bool:
    """A chrome line that cannot be document text: dots, masthead, issue header/date."""
    return (s in (_MASTHEAD, "·", "•") or s in footer_dates or bool(_ISSUE_HDR.fullmatch(s))
            or bool(re.fullmatch(r"[·•.．]+\d{1,3}[·•.．]*|\d{1,3}[·•.．]+", s)))


def _has_anchor(block: list[str], footer_dates: set[str]) -> bool:
    """A header/footer block is stripped only if it carries an anchor line, so a
    table's trailing number cells are never eaten as a page number."""
    return any(_anchor_line(squash(nfkc(x)), footer_dates) for x in block)


def clean_page(page: str, footer_dates: set[str]) -> tuple[list[str], int | None]:
    """Strip running header/footer lines; return (lines, printed page or None)."""
    lines = [ln.rstrip() for ln in page.split("\n")]
    while lines and not squash(nfkc(lines[0])):
        lines.pop(0)
    while lines and not squash(nfkc(lines[-1])):
        lines.pop()
    head = 0
    # up to 7 lines: `·`, two reversed page digits, `·`, masthead/date, a rule line
    while head < len(lines) and head < 7 and _chrome_line(lines[head], footer_dates):
        head += 1
    if not _has_anchor(lines[:head], footer_dates):
        head = 0
    tail = len(lines)
    while tail > head and len(lines) - tail < 8 and _chrome_line(lines[tail - 1], footer_dates):
        tail -= 1
    if not _has_anchor(lines[tail:], footer_dates):
        tail = len(lines)
    chrome = [squash(nfkc(x)) for x in lines[:head] + lines[tail:]]
    digits = [re.sub(r"\D", "", s) for s in chrome
              if not _DATE_FULL.search(s) and not _ISSUE_HDR.search(s)]
    digits = [d for d in digits if d]
    # 2024-25 footers print a two-digit page as two one-digit lines in reversed
    # order, so only a single number is trusted as the printed page.
    printed = int(digits[0]) if len(digits) == 1 else None
    # Map the punctuation PUA glyphs, drop lines that are only rules/PUA.
    body = [ln.translate(_PUA_MAP) for ln in lines[head:tail]]
    body = [_PUA.sub("", ln) for ln in body if squash(nfkc(ln))]
    # 2026 margin labels: `第一条` alone, then `第一条` + text (or `第一条` twice).
    # Drop the bare label when the next line repeats it.
    out = []
    for k, ln in enumerate(body):
        s = squash(nfkc(ln))
        if _ARTICLE_LABEL.fullmatch(s) and k + 1 < len(body):
            if squash(nfkc(body[k + 1])).startswith(s):
                continue
        out.append(ln)
    return out, printed


# -------------------------------------------------------------------------- split

@dataclass
class SplitDoc:
    n: int
    title: str
    wenhao: str
    date: str            # YYYY-MM-DD or ''
    date_precision: str  # day | month | none
    body: str
    printed_page: int | None
    toc_page: int | None


@dataclass
class SplitResult:
    ok: bool
    reason: str = ""
    docs: list[SplitDoc] = field(default_factory=list)
    toc_count: int = 0
    detail: list[str] = field(default_factory=list)


class _Body:
    """Body text with a normalized matching view and offset maps back to it."""

    def __init__(self, page_lines: list[tuple[int, list[str]]]):
        chunks, self.page_starts = [], []
        pos = 0
        for idx, lines in page_lines:
            self.page_starts.append((pos, idx))
            s = "\n".join(lines) + "\n"
            chunks.append(s)
            pos += len(s)
        self.text = "".join(chunks)
        keys, offs = [], []
        for i, ch in enumerate(self.text):
            k = norm_key(ch)
            for kc in k:
                keys.append(kc)
                offs.append(i)
        self.key = "".join(keys)
        self.off = offs

    def page_of(self, text_pos: int) -> int:
        idx = self.page_starts[0][1]
        for start, pidx in self.page_starts:
            if start <= text_pos:
                idx = pidx
            else:
                break
        return idx

    def key_start_of_page(self, pidx: int) -> int:
        for start, p in self.page_starts:
            if p == pidx:
                # first key index whose text offset >= start
                lo, hi = 0, len(self.off)
                while lo < hi:
                    mid = (lo + hi) // 2
                    if self.off[mid] < start:
                        lo = mid + 1
                    else:
                        hi = mid
                return lo
        return 0


def _fuzzy_before(key: str, end: int, target: str, slack: int = 40) -> tuple[int, float]:
    """Best start s in [end-len-slack, end-len+slack] for key[s:end]~target."""
    best, best_r = -1, 0.0
    L = len(target)
    for s in range(max(0, end - L - slack), max(0, end - L + slack) + 1):
        r = difflib.SequenceMatcher(None, key[s:end], target, autojunk=False).ratio()
        if r > best_r:
            best, best_r = s, r
    return best, best_r


def _locate(body: _Body, e: TocEntry, cursor: int) -> tuple[int, str] | None:
    """Key index where entry e starts (>= cursor), and how it was found."""
    tkey, wkey = norm_key(e.title), norm_key(e.wenhao)
    is_order = "令第" in wkey
    # 1. exact title, confirmed by the 文号 nearby (head line `date  文号` follows the
    #    title; a 令 prints 令第N号 BEFORE its preface and title).
    pos = body.key.find(tkey, cursor)
    while pos != -1:
        if not wkey:
            return pos, "title"
        lo = max(cursor, pos - 400) if is_order else pos
        hi = pos + len(tkey) + 60 if not is_order else pos
        w = body.key.find(wkey, lo, hi + len(wkey))
        if w != -1:
            return (w if is_order else pos), "title+wenhao"
        pos = body.key.find(tkey, pos + 1)
    # 1b. the issuer line is sometimes not in the text layer at all (2026第4期 draws
    #     `财政部  交通运输部` as outlines), so try the title from 关于 on, still
    #     confirmed by the 文号 right after it.
    k = tkey.find("关于")
    if wkey and not is_order and k > 0 and len(tkey) - k >= 8:
        tail = tkey[k:]
        pos = body.key.find(tail, cursor)
        while pos != -1:
            if body.key.find(wkey, pos, pos + len(tail) + 60 + len(wkey)) != -1:
                return pos, "title_from_guanyu+wenhao"
            pos = body.key.find(tail, pos + 1)
    # 2. exact 文号 (the head line), confirmed by a fuzzy title just before it — the
    #    path OCR text takes, where one misread character breaks an exact title.
    if wkey and not is_order:
        w = body.key.find(wkey, cursor)
        while w != -1:
            # the head line is `date 文号`: the title ends where the date begins
            end = w
            dm = re.search(r"(?:19|20)\d{2}年\d{1,2}月\d{1,2}日$", body.key[max(0, w - 16):w])
            if dm:
                end = w - len(dm.group(0))
            s, r = _fuzzy_before(body.key, end, tkey, slack=40)
            if r >= 0.85 and s >= cursor:
                return s, f"wenhao+fuzzy_title({r:.2f})"
            w = body.key.find(wkey, w + 1)
    return None


def _doc_date(head: str) -> tuple[str, str]:
    """The document's own date: the first date in its head (title + date/文号 line)."""
    k = squash(nfkc(head))
    m = _DATE_FULL.search(k)
    if m:
        y, mo, d = (int(x) for x in m.groups())
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}", "day"
    m = _DATE_MONTH.search(k)
    if m:
        y, mo = (int(x) for x in m.groups())
        if 1 <= mo <= 12:
            return f"{y:04d}-{mo:02d}-01", "month"
    return "", "none"


MIN_BODY_CHARS = 80
_ORDER_SIGNED = re.compile(r"部长[:：]?[一-鿿]{2,4}((?:19|20)\d{2}年\d{1,2}月\d{1,2}日)")


def _back_over_issuer(text: str, line_start: int, tkey: str) -> int:
    """When a document was found by its title FROM 关于, include the issuer line(s)
    just above it if they are there (OCR reads `财政部、中国人民银行` as
    `财政部 5 中国人民银行`, which defeats the exact match but not this)."""
    issuer = tkey[: tkey.find("关于")]
    if not issuer:
        return line_start
    start = line_start
    for _ in range(2):
        prev = text.rfind("\n", 0, max(0, start - 1)) + 1
        line = norm_key(text[prev:start])
        if not line or len(line) > len(issuer) + 4:
            break
        if difflib.SequenceMatcher(None, line, issuer, autojunk=False).ratio() < 0.6 \
                and line not in issuer:
            break
        start = prev
    return start


def split_issue(pages: list[str]) -> SplitResult:
    """Split one issue's page texts into documents, validated against its 目录."""
    if not any(p.strip() for p in pages):
        return SplitResult(False, "no_text_layer")
    found = find_toc(pages)
    if not found:
        return SplitResult(False, "no_toc")
    toc_lines, front_last = found
    entries = parse_toc(toc_lines)
    res = SplitResult(False, toc_count=len(entries))
    if not entries:
        res.reason = "toc_empty"
        return res
    bad = [k for k, e in enumerate(entries, 1) if len(norm_key(e.title)) < 6]
    if bad:
        res.reason = f"toc_entry_without_title:{bad}"
        return res

    fdates = _footer_dates(pages)
    cleaned = []
    offsets = Counter()
    # NB: Latin-heavy pages are front matter only when they follow the 目录
    # (find_toc folds those into front_last). A body page can be mostly Latin: the
    # 2026第6期 财库〔2026〕10号 annex lists 46 US entities by English name.
    for idx in range(front_last + 1, len(pages)):
        lines, printed = clean_page(pages[idx], fdates)
        cleaned.append((idx, lines))
        if printed is not None:
            offsets[printed - idx] += 1
    if not cleaned:
        res.reason = "no_body_pages"
        return res
    offset = None
    if offsets:
        (o, n), = offsets.most_common(1)
        if n >= 2 and n >= 0.6 * sum(offsets.values()):
            offset = o
    body = _Body(cleaned)

    starts: list[int] = []
    cursor = 0
    for k, e in enumerate(entries, 1):
        c = cursor
        if e.page is not None and offset is not None:
            c = max(cursor, body.key_start_of_page(e.page - offset))
        hit = _locate(body, e, c)
        if hit is None and c != cursor:
            hit = _locate(body, e, cursor)
        if hit is None:
            res.reason = f"toc_entry_not_found:{k}:{e.title[:30]}"
            return res
        pos, how = hit
        tpos = body.off[pos]
        # back up to the start of the line the document begins on
        line_start = body.text.rfind("\n", 0, tpos) + 1
        if how.startswith("title_from_guanyu"):
            line_start = _back_over_issuer(body.text, line_start, norm_key(e.title))
        pidx = body.page_of(line_start)
        printed = pidx + offset if offset is not None else None
        if e.page is not None and printed is not None and printed != e.page:
            res.reason = f"toc_page_mismatch:{k}:toc={e.page}:found={printed}"
            return res
        if starts and line_start <= starts[-1]:
            res.reason = f"toc_order_violation:{k}"
            return res
        starts.append(line_start)
        res.detail.append(f"{k}:{how}:p{printed}")
        cursor = pos + len(norm_key(e.title)) if how.startswith("title") else pos + 1
    if len(starts) != len(entries):  # cannot happen past the loop; kept as the invariant
        res.reason = f"count_mismatch:{len(starts)}!={len(entries)}"
        return res

    for k, (e, s) in enumerate(zip(entries, starts), 1):
        end = starts[k] if k < len(starts) else len(body.text)
        text = body.text[s:end].strip()
        if len(squash(text)) < MIN_BODY_CHARS:
            res.reason = f"body_too_short:{k}:{len(squash(text))}"
            res.docs = []
            return res
        head = text[: len(e.title) + 260]
        date, prec = _doc_date(head)
        if "令第" in e.wenhao:
            # A 令's preface says when the 部务会议 passed it (`已于2023年12月29日…
            # 审议通过`); the order's own date is the one under the minister's name.
            sm = _ORDER_SIGNED.search(squash(nfkc(text[:600])))
            if sm:
                date, prec = _doc_date(sm.group(1))
        pidx = body.page_of(s)
        res.docs.append(SplitDoc(
            n=k, title=e.title, wenhao=norm_wenhao(e.wenhao), date=date, date_precision=prec,
            body=text, printed_page=(pidx + offset if offset is not None else None),
            toc_page=e.page,
        ))
    res.ok = True
    return res


# -------------------------------------------------------------------- discovery

@dataclass
class Issue:
    year: int
    no: int
    title: str
    issue_url: str
    pdf_url: str = ""
    pdf_posted: str = ""

    @property
    def key(self) -> str:
        return f"{self.year}-{self.no:02d}"


_ISSUE_TITLE = re.compile(r"财政部文告(\d{4})年第([一二三四五六七八九十]+)期")


def discover_issues(years: list[int]) -> list[Issue]:
    """Year index -> its latest issue page -> the year's sibling issue list -> PDF link."""
    out: list[Issue] = []
    for y in years:
        yi = urljoin(WENGAO_INDEX, f"wg{y}/index.htm")
        try:
            html = fetch(yi)
        except Exception as e:  # noqa: BLE001
            log.error(f"  gazette year {y}: index failed: {e}")
            continue
        m = re.search(r'location\.replace\(["\']([^"\']+)["\']', html)
        latest = urljoin(yi, m.group(1)) if m else yi
        try:
            lh = fetch(latest)
        except Exception as e:  # noqa: BLE001
            log.error(f"  gazette year {y}: latest issue failed: {e}")
            continue
        seen = {}
        for href, t in re.findall(r'<li><a href="(\.\.?/[^"]*)" id="\d+">([^<]+)</a>', lh):
            tm = _ISSUE_TITLE.search(t)
            if tm and int(tm.group(1)) == y:
                seen[urljoin(latest, href)] = (int(tm.group(1)), CN_NUM[tm.group(2)], t.strip())
        for url, (yy, no, t) in sorted(seen.items(), key=lambda kv: kv[1][1]):
            iss = Issue(yy, no, t, url)
            try:
                ih = fetch(url)
            except Exception as e:  # noqa: BLE001
                log.error(f"  {t}: issue page failed: {e}")
                out.append(iss)
                continue
            pm = re.search(r'href="(\./[^"]+\.pdf)"[^>]*>[^<]*</a>\s*<span>([^<]*)</span>', ih)
            if pm:
                iss.pdf_url = urljoin(url, pm.group(1))
                iss.pdf_posted = pm.group(2).strip()
            out.append(iss)
            time.sleep(REQUEST_DELAY)
    return out


def fetch_pdf(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _ordered_page_text(page) -> str:
    """Page text in READING order.

    The 2026 issues are two-column and their content stream draws the left column
    BEFORE the centred document head, so plain get_text() puts a document's first
    column ahead of its own title (2026第4期 p3) and the split would hand that column
    to the previous document. On a page with both a left and a right column, emit:
    margin-zone blocks (running header/footer) in stream order first, then, in bands
    separated by blocks that straddle the gutter, the left column then the right.
    Single-column pages keep plain get_text(), which reads correctly.
    """
    W, H = page.rect.width, page.rect.height
    mid, g = W / 2, 0.02 * W
    blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    margin = [b for b in blocks if b[3] < 0.1 * H or b[1] > 0.92 * H]
    body = [b for b in blocks if b not in margin]
    left = [b for b in body if b[2] <= mid + g]
    right = [b for b in body if b[0] >= mid - g]
    if len(left) < 5 or len(right) < 5:
        return page.get_text()
    full = sorted((b for b in body if b not in left and b not in right), key=lambda b: b[1])
    out = [b[4] for b in margin]
    edges = [b[1] for b in full] + [H + 1]
    lo = -1.0
    for k, hi in enumerate(edges):
        def in_band(b):
            c = (b[1] + b[3]) / 2
            return lo <= c < hi
        out += [b[4] for b in sorted(filter(in_band, left), key=lambda b: b[1])]
        out += [b[4] for b in sorted(filter(in_band, right), key=lambda b: b[1])]
        if k < len(full):
            out.append(full[k][4])
            lo = full[k][1]
    return "".join(t if t.endswith("\n") else t + "\n" for t in out)


def pdf_pages(pdf_bytes: bytes) -> list[str]:
    import pymupdf
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        return [_ordered_page_text(p) for p in doc]


# ----------------------------------------------------------------- held-doc dedup

def _title_sim(a: str, b: str) -> float:
    a, b = norm_key(a), norm_key(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def _held_candidates(ref: sqlite3.Connection, docs: list[SplitDoc]) -> list[tuple]:
    """Rows of the reference corpus that could be one of `docs`: same 文号 year and
    number (document_number formats vary: full-width digits, [] brackets, so the
    canonical comparison happens in Python), or the exact same title.

    Index-only on purpose: the live documents.db is ~16 GB, and a LIKE over
    document_number in a table scan read it at ~10 MB/s (measured 2026-11-30: ~25
    minutes per pass). `document_number > ''` is answered from idx_documents_docnum
    (rowid + 文号, a covering scan), the title test from idx_documents_lens.
    """
    wanted = {d.wenhao for d in docs if d.wenhao}
    ids = set()
    for rid, dn in ref.execute("SELECT id, document_number FROM documents WHERE document_number > ''"):
        if norm_wenhao(dn) in wanted:
            ids.add(rid)
    titles = sorted({d.title for d in docs})
    for i in range(0, len(titles), 400):
        chunk = titles[i:i + 400]
        q = ",".join("?" for _ in chunk)
        ids.update(r[0] for r in ref.execute(f"SELECT id FROM documents WHERE title IN ({q})", chunk))
    rows: list[tuple] = []
    ids = sorted(ids)
    for i in range(0, len(ids), 400):
        chunk = ids[i:i + 400]
        q = ",".join("?" for _ in chunk)
        rows += ref.execute(
            f"SELECT id, site_key, title, document_number, url, date_published "
            f"FROM documents WHERE id IN ({q})",
            chunk).fetchall()
    return rows


TITLE_MATCH_DAYS = 60


def _days_apart(a: str, b: str) -> float:
    """Days between two YYYY-MM-DD-ish dates; inf when either is unknown, so an
    undated held row can never be matched on its title alone."""
    from datetime import date
    try:
        da = date.fromisoformat((a or "")[:10])
        db = date.fromisoformat((b or "")[:10].replace("/", "-"))
    except ValueError:
        return float("inf")
    return abs((da - db).days)


def find_held(ref: sqlite3.Connection | None, docs: list[SplitDoc],
              rows: list[tuple] | None = None) -> dict[int, list[tuple]]:
    """For each split doc, the reference-corpus rows that are the same document.

    Same document = same canonical 文号 AND a similar title (>= 0.6, or containment):
    the 文号 is the identifier, the title guards against a mistyped or reused number.
    A doc can also match on an identical normalized title, but ONLY when the held
    row carries no conflicting 文号 and is dated within TITLE_MATCH_DAYS of it:
    MOF reissues 管理办法 under the SAME title as new editions (财资环〔2021〕100号 →
    〔2024〕6号 → 〔2026〕7号 are all 《重点生态保护修复治理资金管理办法》的通知), and
    a title-only rule skipped two new editions as "already held" on the first run.
    Same title with a different 文号 is `title_other_edition`; a shared 文号 with a
    dissimilar title is `wenhao_conflict`. Neither is treated as held.
    Returns {n: [(id, site_key, title, document_number, url, how), ...]}.
    """
    if rows is None:
        rows = _held_candidates(ref, docs)
    out: dict[int, list[tuple]] = {}
    for d in docs:
        seen = set()
        for rid, site, title, dn, url, *rest in rows:
            if rid in seen:
                continue
            ref_date = rest[0] if rest else ""
            ref_wh = norm_wenhao(dn or "")
            same_wh = bool(d.wenhao) and ref_wh == d.wenhao
            sim = _title_sim(d.title, title or "")
            if same_wh and sim >= 0.6:
                how = f"wenhao+title({sim:.2f})"
            elif same_wh:
                how = f"wenhao_conflict({sim:.2f})"
            elif norm_key(d.title) == norm_key(title or ""):
                if ref_wh and d.wenhao and ref_wh != d.wenhao:
                    how = f"title_other_edition({dn})"
                elif _days_apart(d.date, ref_date) > TITLE_MATCH_DAYS:
                    how = f"title_other_edition({ref_date})"
                else:
                    how = "title"
            else:
                continue
            seen.add(rid)
            out.setdefault(d.n, []).append((rid, site, title, dn, url, how))
    return out


# --------------------------------------------------------------------------- run

def _date_ts(date: str) -> int:
    from crawlers.mof import _parse_date
    return _parse_date(date) if date else 0


def _issue_pages(iss: Issue, pdf_dir, text_dir) -> tuple[list[str] | None, str, str]:
    """(pages, text source, error). OCR/text files in text_dir win over the PDF."""
    if text_dir:
        for name in (f"{iss.key}.ocr.txt", f"{iss.key}.txt"):
            p = Path(text_dir) / name
            if p.exists():
                src = "ocr_vision" if name.endswith(".ocr.txt") else "text_file"
                return split_pages(p.read_text(encoding="utf-8")), src, ""
    cached = Path(pdf_dir) / f"{iss.key}.pdf" if pdf_dir else None
    try:
        if cached and cached.exists():
            data = cached.read_bytes()
        else:
            data = fetch_pdf(iss.pdf_url)
            if cached:
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(data)
            time.sleep(REQUEST_DELAY)
        return pdf_pages(data), "layer", ""
    except Exception as e:  # noqa: BLE001
        return None, "", f"pdf_fetch_failed:{e}"


def run_split(conn: sqlite3.Connection | None, years: list[int], *, pdf_dir: Path | None = None,
              text_dir: Path | None = None, ref: sqlite3.Connection | None = None,
              dry_run: bool = False, issues: list[Issue] | None = None) -> dict:
    """Discover, fetch, split (all issues), check held docs (one query), store.

    An issue that fails its 目录 check contributes NOTHING. Returns a summary dict.
    """
    from crawlers.mof import SITE_CFG, SITE_KEY
    summary = {"issues": 0, "split": [], "refused": [], "docs": 0, "stored": 0,
               "held_mof": [], "held_elsewhere": [], "wenhao_conflict": [], "other_edition": [],
               "already_in_db": 0,
               "undated": [], "month_only": [], "rows": []}
    if issues is None:
        issues = discover_issues(years)
    summary["issues"] = len(issues)
    log.info(f"=== 财政部文告 split: {len(issues)} issues in {years[0]}-{years[-1]} ===")

    # Phase 1: split every issue; refused issues drop out whole.
    ok: list[tuple[Issue, SplitResult, str, str]] = []
    for iss in issues:
        if not iss.pdf_url:
            log.error(f"REFUSED {iss.key} {iss.title}: no_pdf_link ({iss.issue_url})")
            summary["refused"].append((iss.key, "no_pdf_link"))
            continue
        pages, text_src, err = _issue_pages(iss, pdf_dir, text_dir)
        if pages is None:
            log.error(f"REFUSED {iss.key}: {err}")
            summary["refused"].append((iss.key, err))
            continue
        res = split_issue(pages)
        if not res.ok:
            log.error(f"REFUSED {iss.key} {iss.title}: {res.reason} "
                      f"(目录 entries={res.toc_count}, text={text_src or 'layer'}) "
                      f"-- storing NOTHING for this issue")
            summary["refused"].append((iss.key, res.reason))
            continue
        log.info(f"  {iss.key}: 目录 {res.toc_count} = split {len(res.docs)} ({text_src}) "
                 f"[{' '.join(res.detail)}]")
        fd = _footer_dates(pages)
        issue_date = _doc_date(sorted(fd)[0])[0] if fd else ""
        ok.append((iss, res, text_src, issue_date))
        summary["split"].append((iss.key, len(res.docs), text_src))
        summary["docs"] += len(res.docs)

    # Phase 2: one held-document lookup against the reference corpus.
    all_docs = [d for _, res, _, _ in ok for d in res.docs]
    held_by_key: dict = {}
    if ref is not None and all_docs:
        # One scan of the corpus for candidates, then match per issue (d.n repeats
        # across issues).
        cand = _held_candidates(ref, all_docs)
        for iss, res, _, _ in ok:
            for n, ms in find_held(None, res.docs, rows=cand).items():
                held_by_key[(iss.key, n)] = ms

    # Phase 3: store.
    if not dry_run and conn is not None:
        store_site(conn, SITE_KEY, SITE_CFG)
    for iss, res, text_src, issue_date in ok:
        for d in res.docs:
            url = f"{iss.pdf_url}#doc={d.n}"
            matches = held_by_key.get((iss.key, d.n), [])
            if any(m[4] == url for m in matches):      # this very row, from an earlier run
                summary["already_in_db"] += 1
                continue
            tag = f"{iss.key}#{d.n} {d.wenhao or '-'} {d.title[:40]}"
            not_same = ("wenhao_conflict", "title_other_edition")
            conflicts = [m for m in matches if m[5].startswith(not_same)]
            real = [m for m in matches if not m[5].startswith(not_same)]
            for m in conflicts:
                key = "wenhao_conflict" if m[5].startswith("wenhao_conflict") else "other_edition"
                summary[key].append((tag, m[0], m[1], m[5], m[2][:40]))
            mof_held = [m for m in real if m[1] == SITE_KEY]
            if mof_held:
                summary["held_mof"].append((tag, mof_held[0][0], mof_held[0][4], mof_held[0][5]))
                continue
            if real:
                summary["held_elsewhere"].append((tag, [(m[0], m[1]) for m in real]))
            if d.date_precision == "none":
                summary["undated"].append(tag)
            elif d.date_precision == "month":
                summary["month_only"].append(tag)
            relation = (f"issue={iss.key};doc={d.n};of={len(res.docs)};issue_date={issue_date};"
                        f"pdf_posted={iss.pdf_posted};toc_page={d.toc_page or ''};"
                        f"date_precision={d.date_precision};text={text_src}")
            row = {
                "title": d.title,
                "document_number": d.wenhao,
                "publisher": "财政部",
                "date_written": _date_ts(d.date),
                "date_published": d.date,
                "body_text_cn": d.body,
                "url": url,
                "classify_main_name": SECTION_LABEL,
                "relation": relation,
            }
            summary["rows"].append(row)
            if dry_run or conn is None:
                continue
            exists = conn.execute("SELECT id FROM documents WHERE url = ? AND url != ''",
                                  (url,)).fetchone()
            if exists:
                summary["already_in_db"] += 1
                continue
            row["id"] = next_id(conn)
            store_document(conn, SITE_KEY, row)
            summary["stored"] += 1
        if not dry_run and conn is not None:
            conn.commit()
    return summary


def parse_years(spec: str) -> list[int]:
    if "-" in spec:
        a, b = spec.split("-", 1)
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in spec.split(",")]


def print_summary(s: dict) -> None:
    log.info("=== 财政部文告 split summary ===")
    log.info(f"  issues discovered: {s['issues']}")
    log.info(f"  split: {len(s['split'])} issues -> {s['docs']} documents")
    log.info(f"  refused: {len(s['refused'])}")
    for k, r in s["refused"]:
        log.error(f"    REFUSED {k}: {r}")
    log.info(f"  already held under a MOF page (skipped): {len(s['held_mof'])}")
    for t, rid, url, how in s["held_mof"]:
        log.info(f"    {t}  ->  id {rid} {url} [{how}]")
    log.info(f"  held on another site (stored anyway, pooled later by doc_identity): "
             f"{len(s['held_elsewhere'])}")
    for t, ms in s["held_elsewhere"]:
        log.info(f"    {t}  ->  {ms[:4]}")
    if s["wenhao_conflict"]:
        log.warning(f"  same 文号, dissimilar title (NOT treated as held): {len(s['wenhao_conflict'])}")
        for c in s["wenhao_conflict"]:
            log.warning(f"    {c}")
    if s["other_edition"]:
        log.info(f"  same title, another edition (NOT treated as held): {len(s['other_edition'])}")
        for c in s["other_edition"]:
            log.info(f"    {c}")
    log.info(f"  undated: {len(s['undated'])}; month-precision dates: {len(s['month_only'])}")
    for t in s["undated"]:
        log.warning(f"    UNDATED {t}")
    log.info(f"  stored: {s['stored']} (already in this DB: {s['already_in_db']})")


def open_ref(path: str) -> sqlite3.Connection:
    """Open a reference DB strictly read-only (the live corpus, for held-doc dedup)."""
    uri = f"file:{os.path.abspath(path)}?mode=ro"
    c = sqlite3.connect(uri, uri=True, timeout=30)
    c.execute("PRAGMA busy_timeout=30000")
    return c
