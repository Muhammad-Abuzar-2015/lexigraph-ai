"""Local half of the Clause Extraction agent: the model trained on CUAD.

It runs on this computer, reads the whole document in one go and proposes passages with the exact position of each one.
What the language model proposes is collected separately; ``classification_agent.reconcile`` brings the two together.
"""
from __future__ import annotations

from bisect import bisect_right

from core.events import emit
from cuad.extractor import get_extractor
from tools.registry import registry

GRANTS = {"read_document"}
SEP = "\n\n"


def join_pages(pages: list[dict]) -> tuple[str, list[tuple[int, int]]]:
    """One text for the model plus (offset, page number) marks to find the way back."""
    parts, marks, at = [], [], 0
    for p in pages:
        marks.append((at, p["page"]))
        parts.append(p["text"])
        at += len(p["text"]) + len(SEP)
    return SEP.join(parts), marks


def to_page(marks: list[tuple[int, int]], lengths: dict[int, int], start: int, end: int) -> tuple[int, int, int]:
    """Document offsets to (page, start, end). A passage that crosses a page break keeps the longer side."""
    i = bisect_right([m[0] for m in marks], start) - 1
    base, page = marks[i]
    s, e = start - base, end - base
    if e > lengths[page] and i + 1 < len(marks):
        nbase, npage = marks[i + 1]
        if end - nbase > lengths[page] - s:
            return npage, 0, min(end - nbase, lengths[npage])
    return page, min(s, lengths[page]), min(e, lengths[page])


MIN_PRECISION = 0.35  # a category the model was wrong about more often than this on validation is not reported on its word alone
MIN_SHARE = 0.2       # on one passage, a label far weaker than the strongest one is an echo of it ("non-compete" and "no-solicit")


def worth_reporting(findings: list[dict]) -> list[dict]:
    """The benchmark counts everything above the cut-offs. A review should not repeat the model's known weak spots."""
    best: dict[tuple[int, int], float] = {}
    for f in findings:
        k = (f["start"], f["end"])
        best[k] = max(best.get(k, 0.0), f["score"])
    return [f for f in findings if f["validation_precision"] >= MIN_PRECISION and f["score"] >= MIN_SHARE * best[(f["start"], f["end"])]]


def run_cuad_model(state: dict) -> dict:
    ex = get_extractor()
    if ex is None:
        emit("note", node="cuad_model", message="no CUAD model is installed or it is switched off; the language model works alone")
        return {"model_findings": [], "extractor": {"name": None}}
    pages = [p for p in state["document"]["pages"] if p["text"].strip()]
    only = set(state.get("reanalyze_pages") or [])
    text, marks = join_pages(pages)
    lengths = {p["page"]: len(p["text"]) for p in pages}
    res = registry.call("extract_cuad_clauses", {"text": text}, GRANTS)
    out = []
    for f in worth_reporting(res["findings"]):
        page, s, e = to_page(marks, lengths, f["start"], f["end"])
        quote = next(p["text"] for p in pages if p["page"] == page)[s:e]
        if len(quote.strip()) < 3 or (only and page not in only):
            continue
        out.append({"clause_type": f["category"], "page": page, "start": s, "end": e, "quote": quote, "score": f["score"],
                    "confidence": max(f["score"], f["validation_precision"])})
    emit("note", node="cuad_model", message=f"{ex.name} proposed {len(out)} passage(s) on this computer", model=ex.name, findings=len(out))
    return {"model_findings": out, "extractor": {"name": ex.name, "findings": len(out)}}
