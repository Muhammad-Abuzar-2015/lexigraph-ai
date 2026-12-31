"""Server-side page rendering and quote location, so the workspace can highlight real evidence.

* ``render_page_png``: rasterise one page with pypdfium2 (bounded scale).
* ``locate_quote``: find where a verbatim quote sits on a page using pdfplumber word boxes. Returns boxes as
  fractions of the page (0..1) so the client can overlay them at any zoom. Returns [] when it cannot find the text
  (e.g. scanned pages); the UI then simply shows the page without a highlight rather than guessing.
"""
from __future__ import annotations

import io
import re
from difflib import SequenceMatcher
from pathlib import Path

from core.pdfium import PDFIUM_LOCK

MAX_SCALE = 3.0
_norm = re.compile(r"[^\w]+", re.UNICODE)


def _tok(s: str) -> str:
    return _norm.sub("", s).lower()


def render_page_png(path: Path, page: int, scale: float = 1.5) -> bytes:
    import pypdfium2 as pdfium
    scale = max(0.5, min(float(scale), MAX_SCALE))
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(str(path))
        try:
            if not 1 <= page <= len(pdf):
                raise IndexError("page out of range")
            img = pdf[page - 1].render(scale=scale).to_pil().convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=False)
            return buf.getvalue()
        finally:
            pdf.close()


def _words(pg) -> tuple[str, list[tuple[int, int, dict]]]:
    """Joined normalised text of a page plus, for each word, its character span in that text."""
    joined, spans, pos = [], [], 0
    for w in pg.extract_words(keep_blank_chars=False, use_text_flow=False):
        t = _tok(w["text"])
        if t:
            joined.append(t)
            spans.append((pos, pos + len(t), w))
            pos += len(t)
    return "".join(joined), spans


def _find(text: str, spans: list, quote: str) -> tuple[list[dict], float]:
    target = _tok(quote)
    if len(target) < 3 or not text:
        return [], 0.0
    at, ratio = text.find(target), 1.0
    end = at + len(target)
    if at < 0:  # tolerate small extraction differences: anchor on the longest common run, then score the window
        m = SequenceMatcher(None, text, target, autojunk=False).find_longest_match(0, len(text), 0, len(target))
        if m.size < min(24, len(target) * 0.4):
            return [], 0.0
        at = max(0, m.a - m.b)
        end = min(len(text), at + len(target))
        ratio = SequenceMatcher(None, text[at:end], target, autojunk=False).ratio()
        if ratio < 0.85:
            return [], round(ratio, 3)
    return [w for a, b, w in spans if b > at and a < end], round(ratio, 3)


def _boxes(words: list[dict], W: float, H: float) -> list[dict]:
    lines: list[list[dict]] = []
    for w in words:
        if lines and abs(lines[-1][-1]["top"] - w["top"]) < 3:
            lines[-1].append(w)
        else:
            lines.append([w])
    out = []
    for ln in lines:
        x0, x1 = min(w["x0"] for w in ln), max(w["x1"] for w in ln)
        y0, y1 = min(w["top"] for w in ln), max(w["bottom"] for w in ln)
        out.append({"x": round(x0 / W, 5), "y": round(y0 / H, 5), "w": round((x1 - x0) / W, 5), "h": round((y1 - y0) / H, 5)})
    return out


def locate_many(path: Path, items: dict[str, tuple[int, str]]) -> dict:
    """Page sizes plus highlight boxes for every quote, opening the file once.

    Boxes are fractions of the page. A quote that cannot be found (a scanned page, say) gets no boxes;
    a position is never guessed."""
    import pdfplumber
    out: dict = {"pages": [], "items": {}}
    by_page: dict[int, list[str]] = {}
    for key, (page, _) in items.items():
        by_page.setdefault(page, []).append(key)
    with pdfplumber.open(str(path)) as pdf:
        for no, pg in enumerate(pdf.pages, 1):
            W, H = float(pg.width), float(pg.height)
            out["pages"].append({"page": no, "width": W, "height": H})
            keys = by_page.get(no)
            if not keys:
                continue
            text, spans = _words(pg)
            for k in keys:
                words, ratio = _find(text, spans, items[k][1])
                out["items"][k] = {"page": no, "boxes": _boxes(words, W, H), "matched": ratio}
            pg.close()
    return out
