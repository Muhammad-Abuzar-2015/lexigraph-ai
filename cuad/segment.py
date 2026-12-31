"""Split contract text into clause-sized segments without ever changing an offset.

A segment is a ``(start, end)`` pair into the original string, so ``text[start:end]`` is always verbatim.
"""
from __future__ import annotations

import re

_PARA = re.compile(r"\n[ \t\r\f\v]*\n+|\f")
_SENT = re.compile(r"(?<=[.;:?!])[\"”’)\]]*\s+(?=[\"“‘(\[]*[A-Z0-9(\[])")
_ABBREV = re.compile(r"(?:\b(?:Inc|Corp|Ltd|Co|LLC|L\.L\.C|No|Nos|Sec|Art|Mr|Mrs|Ms|Dr|St|vs|v|e\.g|i\.e|etc|U\.S|N\.V|S\.A|Jr|Sr|Esq|approx|Dept|Attn|Tel|Ph\.D|a\.m|p\.m)|\b[A-Z])\.$")
_NUMBER = re.compile(r"(?:^|\s)\(?(?:\d{1,3}(?:\.\d{1,3})*|[ivxlc]{1,5}|[A-Za-z])[.)]$")
_HEADISH = re.compile(r"(?:Section|Article|Exhibit|Schedule)\s+[\d.]+\.?$", re.I)
MAX_CHARS = 1500


def _strip(text: str, s: int, e: int) -> tuple[int, int]:
    while s < e and text[s].isspace():
        s += 1
    while e > s and text[e - 1].isspace():
        e -= 1
    return s, e


def segments(text: str) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    last = 0
    blocks = []
    for m in _PARA.finditer(text):
        blocks.append((last, m.start()))
        last = m.end()
    blocks.append((last, len(text)))
    for bs, be in blocks:
        cut = bs
        for m in _SENT.finditer(text, bs, be):
            head = text[max(bs, m.start() - 24):m.start() + 1].rstrip()
            head = head if head and head[-1] in ".;:?!)" else text[max(bs, m.start() - 24):m.start()]
            if _ABBREV.search(head) or _NUMBER.search(head) or _HEADISH.search(head):
                continue
            if text[m.start() - 1] == ":":  # a lead-in belongs with what it introduces unless both are long
                continue
            out.append((cut, m.start()))
            cut = m.end()
        out.append((cut, be))
    final: list[tuple[int, int]] = []
    for s, e in out:
        s, e = _strip(text, s, e)
        while e - s > MAX_CHARS:  # unpunctuated tables and lists: cut at whitespace
            c = text.rfind(" ", s + MAX_CHARS // 2, s + MAX_CHARS)
            c = c if c > s else s + MAX_CHARS
            final.append(_strip(text, s, c))
            s, _ = _strip(text, c, e)
        if e - s >= 2:
            final.append((s, e))
    return final
