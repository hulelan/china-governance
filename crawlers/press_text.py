"""Small HTML-to-text helpers shared by the press-conference transcript walkers
(gov.py 吹风会, mofcom.py 例行新闻发布会, ndrc.py 网上直播). Pure, no network.

Transcript pages are not article pages: the text sits in a scrolling container
(<div class="online_list">, <div class="art-con"> holding a <table>), often with
nested <div>s, so a lazy `<div ...>(.*?)</div>` regex stops at the first inner
close and keeps one speaker turn. `balanced_div` counts depth instead.
"""
from __future__ import annotations

import html as _html
import re

_DIV_TAG = re.compile(r"<(/?)div\b", re.I)


def html_to_text(fragment: str) -> str:
    """Tags -> text, one line per block element, entities unescaped."""
    t = re.sub(r"<(script|style)\b.*?</\1>", "", fragment, flags=re.S | re.I)
    t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"</(p|li|tr|div|h\d)>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = _html.unescape(t).replace("　", " ").replace("\xa0", " ")
    t = re.sub(r"[ \t\r]+", " ", t)
    t = re.sub(r"\s*\n\s*", "\n", t)
    return t.strip()


def balanced_div(html: str, start: int) -> str:
    """Inner HTML of the <div> whose opening tag starts at `start` (depth-counted)."""
    open_end = html.find(">", start)
    if open_end < 0:
        return ""
    depth, i, m = 1, open_end + 1, None
    while depth:
        m = _DIV_TAG.search(html, i)
        if not m:
            return html[open_end + 1:]
        depth += -1 if m.group(1) else 1
        i = m.end()
    return html[open_end + 1:m.start()]


def div_text(html: str, class_re: str) -> str:
    """Text of the first <div> whose class attribute matches `class_re`, or ''."""
    m = re.search(r'<div[^>]*class="[^"]*' + class_re + r'[^"]*"', html)
    return html_to_text(balanced_div(html, m.start())) if m else ""
