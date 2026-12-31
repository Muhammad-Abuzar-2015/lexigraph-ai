"""Locate quoted evidence inside page text (exact, then fuzzy) and map it to paragraphs.

Offsets refer to the normalised page text produced by the document agent. Canonicalisation
only replaces characters 1:1 so offsets stay valid.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

_CANON = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
    "\u00a0": " ", "\u2212": "-", "\u2022": "*", "\u00ad": "-",
})


def canon(s: str) -> str:
    return s.translate(_CANON)


def collapse(s: str) -> str:
    return re.sub(r"\s+", " ", canon(s)).strip().lower()


def locate_quote(page_text: str, quote: str, fuzzy_threshold: float = 0.9) -> tuple[str, float, int | None, int | None]:
    """Return (status, ratio, start, end) where status is exact | fuzzy | missing."""
    q = canon(quote).strip()
    if len(q) < 8:
        return "missing", 0.0, None, None
    tokens = q.split()
    pattern = r"\s+".join(re.escape(t) for t in tokens)
    text = canon(page_text)
    m = re.search(pattern, text, re.I)
    if m:
        return "exact", 1.0, m.start(), m.end()

    # fuzzy: anchor on early tokens, compare windows with SequenceMatcher
    spans = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    words = [text[a:b].lower() for a, b in spans]
    qwords = [t.lower() for t in tokens]
    n = len(qwords)
    anchors = set(qwords[:3])
    best = (0.0, None, None)
    qjoined = " ".join(qwords)
    for i, w in enumerate(words):
        if w not in anchors:
            continue
        for size in range(max(1, n - 3), n + 4):
            j = i + size
            if j > len(words):
                break
            cand = " ".join(words[i:j])
            sm = SequenceMatcher(None, qjoined, cand, autojunk=False)
            if sm.real_quick_ratio() < fuzzy_threshold or sm.quick_ratio() < fuzzy_threshold:
                continue
            r = sm.ratio()
            if r > best[0]:
                best = (r, spans[i][0], spans[j - 1][1])
    if best[0] >= fuzzy_threshold:
        return "fuzzy", round(best[0], 3), best[1], best[2]
    return "missing", round(best[0], 3), None, None


def paragraph_ids_for_span(paragraphs: list[dict], page: int, start: int | None, end: int | None) -> list[str]:
    if start is None or end is None:
        return []
    return [p["id"] for p in paragraphs if p["page"] == page and p["char_start"] < end and p["char_end"] > start]
