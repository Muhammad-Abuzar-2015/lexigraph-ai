"""Clause Extraction agent: 41 CUAD categories, multi-label, evidence-grounded.

Two independent readers propose: the model trained on CUAD (``agents/cuad_agent.py``) and the configured language model.
The LLM proposes (labels + verbatim quote + page). Code then *disposes*: every quote must be found
in the document (exact or >=0.9 fuzzy) or the finding is rejected. Nothing the model invents survives.
"""
from __future__ import annotations

import re

from difflib import SequenceMatcher

from agents.cuad import CUAD_TYPES, INFORMATIONAL_TYPES
from agents.grounding import locate_quote, paragraph_ids_for_span
from core.events import emit
from core.llm import StructuredOutputError, TransientLLMError, get_gateway, wrap_untrusted
from core.logging import get_logger
from core.runtime import parallel_map
from core.settings import get_settings
from cuad.extractor import get_extractor
from schemas.report import Clause, Evidence, LLMClauseItem

log = get_logger("legallens.classification")

_TYPE_LIST = "\n".join(f"- {name}: {desc}" for name, desc in CUAD_TYPES.items())

SYSTEM = f"""You are a contract clause classifier. Find clauses in the contract text that match the 41 CUAD categories below.

CATEGORIES
{_TYPE_LIST}

RULES
1. "quote" must be copied VERBATIM from the contract text (one clause or sentence group, at most 600 characters). Never paraphrase.
2. "page" is the page number from the "--- PAGE n ---" marker above the quote.
3. "clause_types" lists every category the quote matches (use the exact names above; usually one, at most three).
4. If a category is not clearly present, do not report it. Never invent clauses.
5. "Termination For Convenience" needs a right to end the contract WITHOUT a cause. A right to end it only for breach is not one.
6. "confidence" is a number from 0 to 1 for how sure you are the quote matches the category.
Return ONLY a JSON array of objects: [{{"clause_types": ["..."], "quote": "...", "page": 1, "section": "", "confidence": 0.8}}]"""

STRICT_SUFFIX = "\nA previous attempt returned quotes that could not be found in the text. Be extra careful: copy quotes character-for-character."


# How often the offline rules engine is right about a passage, on 20 CUAD validation contracts
# (evaluation/results/cuad-heuristic-mock-1.validation.json). Used only when it found something the CUAD model did not.
OFFLINE_RULES_PRECISION = 0.34


def _chunks(pages: list[dict], size: int, overlap: int, only_pages: set[int] | None) -> list[list[dict]]:
    chunks, i = [], 0
    step = max(1, size - overlap)
    while i < len(pages):
        chunk = pages[i:i + size]
        if not only_pages or any(p["page"] in only_pages for p in chunk):
            chunks.append(chunk)
        if i + size >= len(pages):
            break
        i += step
    return chunks


def _classify_chunk(args: tuple[list[dict], bool]) -> dict:
    chunk, strict = args
    rng = f"{chunk[0]['page']}-{chunk[-1]['page']}"
    body = "\n".join(f"--- PAGE {p['page']} ---\n{p['text']}" for p in chunk)
    gw = get_gateway()
    attempts = 0
    last_err = ""
    while attempts < 3:
        attempts += 1
        try:
            items = gw.invoke_json("classify", SYSTEM + (STRICT_SUFFIX if strict else ""), wrap_untrusted(body), list[LLMClauseItem])
            return {"pages": rng, "items": [i.model_dump() for i in items], "error": None}
        except (TransientLLMError, StructuredOutputError) as exc:
            last_err = f"{type(exc).__name__}: {str(exc)[:160]}"
            emit("node_retry", node="language_model", pages=rng, attempt=attempts, reason=last_err)
            if attempts < 3:
                import time

                time.sleep(min(8, 1.5 * attempts))
    return {"pages": rng, "items": [], "error": last_err, "page_list": [p["page"] for p in chunk]}


def _ground(items: list[dict], pages_by_no: dict[int, str], paragraphs: list[dict], valid_pages: set[int]) -> tuple[list[dict], list[dict]]:
    accepted, rejected = [], []
    for it in items:
        types = [t for t in it["clause_types"] if t in CUAD_TYPES]
        quote = (it.get("quote") or "").strip()
        if "Termination For Convenience" in types and _FOR_CAUSE_ONLY.search(quote) and not _NO_CAUSE.search(quote):
            types.remove("Termination For Convenience")
            if not types:
                rejected.append({"quote": quote[:200], "page": it["page"], "reason": "for_cause_only", "labels": it["clause_types"]})
                continue
        if not types:
            rejected.append({"quote": quote[:200], "page": it["page"], "reason": "unknown_clause_type", "labels": it["clause_types"]})
            continue
        order = [it["page"]] + [p for p in sorted(valid_pages, key=lambda x: abs(x - it["page"])) if p != it["page"]]
        found = None
        for page in order:
            if page not in pages_by_no:
                continue
            status, ratio, s, e = locate_quote(pages_by_no[page], quote)
            if status != "missing":
                found = (page, status, ratio, s, e)
                break
        if not found:
            rejected.append({"quote": quote[:200], "page": it["page"], "reason": "evidence_not_found", "labels": types})
            continue
        page, status, ratio, s, e = found
        text = pages_by_no[page][s:e]
        conf = float(max(0.0, min(1.0, it.get("confidence", 0.5))))
        grounded_conf = round(conf * (1.0 if status == "exact" else 0.85), 3)
        accepted.append({
            "clause_types": types, "model_confidence": conf, "confidence": grounded_conf, "section": it.get("section") or None,
            "evidence": Evidence(quote=text, page=page, paragraph_ids=paragraph_ids_for_span(paragraphs, page, s, e), char_start=s,
                                 char_end=e, status=status, match_ratio=ratio).model_dump(),  # type: ignore[arg-type]
            "page_corrected": page != it["page"],
        })
    return accepted, rejected


_FOR_CAUSE_ONLY = re.compile(r"\bterminate\b[^.]{0,80}\b(?:only|solely)\b[^.]{0,30}\b(?:breach|cause|default)", re.I)
_NO_CAUSE = re.compile(r"convenience|without cause|any reason|no reason|at any time", re.I)


def _numbers(text: str) -> list[str]:
    return sorted(re.findall(r"\d+(?:[.,]\d+)*", text))


def _merge_and_dedupe(cands: list[dict]) -> list[dict]:
    """Merge candidates whose evidence overlaps (multi-label union) and flag near-duplicates."""
    cands = sorted(cands, key=lambda c: (c["evidence"]["page"], c["evidence"]["char_start"]))
    merged: list[dict] = []
    for c in cands:
        ev = c["evidence"]
        target = None
        for m in merged:
            me = m["evidence"]
            if me["page"] != ev["page"]:
                continue
            overlap = min(me["char_end"], ev["char_end"]) - max(me["char_start"], ev["char_start"])
            shorter = min(me["char_end"] - me["char_start"], ev["char_end"] - ev["char_start"])
            if overlap > 0.5 * max(1, shorter):
                target = m
                break
        if target:
            for t in c["clause_types"]:
                if t not in target["clause_types"]:
                    target["clause_types"].append(t)
            target["found_by"] = sorted({*target["found_by"], *c["found_by"]})
            for t, v in c["model_scores"].items():
                target["model_scores"][t] = max(v, target["model_scores"].get(t, 0.0))
            if c["confidence"] > target["confidence"]:
                target["confidence"], target["model_confidence"] = c["confidence"], c["model_confidence"]
            if len(ev["quote"]) > len(target["evidence"]["quote"]):
                target["evidence"] = ev
        else:
            merged.append(c)
    # near-duplicate detection across pages (e.g. repeated boilerplate in overlapping chunks)
    out: list[dict] = []
    for c in merged:
        c["duplicate_of"] = None
        qa = " ".join(c["evidence"]["quote"].lower().split())
        for prev in out:
            if prev["clause_types"][0] != c["clause_types"][0] or prev.get("duplicate_of"):
                continue
            qb = " ".join(prev["evidence"]["quote"].lower().split())
            if _numbers(qa) != _numbers(qb):
                continue  # same wording, different figures: that is a possible contradiction, never a duplicate
            if SequenceMatcher(None, qa, qb, autojunk=False).quick_ratio() > 0.9 and SequenceMatcher(None, qa, qb, autojunk=False).ratio() >= 0.9:
                c["duplicate_of"] = prev["_tmp_id"]
                break
        c["_tmp_id"] = f"t{len(out)}"
        out.append(c)
    return out


def read_with_language_model(state: dict) -> dict:
    """Language-model half: propose clauses for every page range. Nothing is trusted yet."""
    s = get_settings()
    pages = [p for p in state["document"]["pages"] if p["text"].strip()]
    if not pages:
        raise ValueError("document has no extractable text")
    only = set(state.get("reanalyze_pages") or []) or None
    chunks = _chunks(pages, s.pages_per_chunk, s.chunk_overlap_pages, only)
    emit("note", node="language_model", message=f"read {len(chunks)} text chunk(s) with up to {min(s.llm_concurrency, len(chunks))} model calls in parallel",
         chunks=len(chunks), parallel=min(s.llm_concurrency, len(chunks)))
    results = parallel_map(_classify_chunk, [(c, bool(only)) for c in chunks], max_workers=s.llm_concurrency)
    failures = [r for r in results if r["error"]]
    warnings = []
    if failures:
        warnings.append(f"The language model failed for page range(s) {', '.join(f['pages'] for f in failures)} after retries; those pages were read by the local CUAD model only."
                        if get_extractor() else f"Classification failed for page range(s) {', '.join(f['pages'] for f in failures)} after retries; results are incomplete.")
    return {"llm_findings": [i for r in results for i in r["items"]],
            "chunk_failures": [{"pages": f["pages"], "page_list": f.get("page_list", []), "error": f["error"]} for f in failures], "warnings": warnings}


def _from_model(findings: list[dict], paragraphs: list[dict]) -> list[dict]:
    """Candidates from the local model. Their positions are already exact.

    Confidence is the model's score, or, if higher, how often findings in that category were right on validation contracts."""
    out = []
    for f in findings:
        out.append({"clause_types": [f["clause_type"]], "model_confidence": round(f["score"], 3), "confidence": round(f["confidence"], 3), "section": None,
                    "found_by": ["cuad_model"], "model_scores": {f["clause_type"]: round(f["score"], 3)},
                    "evidence": Evidence(quote=f["quote"], page=f["page"], paragraph_ids=paragraph_ids_for_span(paragraphs, f["page"], f["start"], f["end"]),
                                         char_start=f["start"], char_end=f["end"], status="exact", match_ratio=1.0).model_dump()})
    return out


def reconcile(state: dict) -> dict:
    """Bring both readers together: ground every quote in the document, merge overlaps, number the clauses."""
    doc = state["document"]
    paragraphs = doc["paragraphs"]
    only = set(state.get("reanalyze_pages") or []) or None
    pages_by_no = {p["page"]: p["text"] for p in doc["pages"]}
    accepted, rejected = _ground(state.get("llm_findings") or [], pages_by_no, paragraphs, set(pages_by_no))
    for c in accepted:
        c["found_by"], c["model_scores"] = ["language_model"], {}
    new_clauses = _merge_and_dedupe(accepted + _from_model(state.get("model_findings") or [], paragraphs))
    if get_gateway().info()["mock"] and (state.get("extractor") or {}).get("name"):
        for c in new_clauses:  # say what was measured, not what the rules claim
            if c["found_by"] == ["language_model"]:
                c["confidence"] = min(c["confidence"], OFFLINE_RULES_PRECISION)
    both = sum(len(c["found_by"]) == 2 for c in new_clauses)
    by_model = sum(c["found_by"] == ["cuad_model"] for c in new_clauses)
    emit("note", node="classification", message=f"{len(new_clauses)} passage(s): {both} found by both readers, {by_model} by the CUAD model only, {len(new_clauses) - both - by_model} by the language model only",
         both=both, cuad_model_only=by_model, language_model_only=len(new_clauses) - both - by_model, proposed=len(accepted) + len(rejected), rejected=sum(r["reason"] != "for_cause_only" for r in rejected))

    # when re-analysing only some pages, keep previous clauses from other pages
    prior = [c for c in state.get("clauses", []) if c["evidence"]["page"] not in only] if only else []
    all_c = prior + new_clauses
    all_c.sort(key=lambda c: (c["evidence"]["page"], c["evidence"].get("char_start") or 0))
    old_ids = {id(c): c.get("id") for c in all_c}
    for i, c in enumerate(all_c, start=1):
        c["id"] = f"c-{i:03d}"
    remap = {old_ids[id(c)]: c["id"] for c in all_c if old_ids[id(c)]}
    remap.update({c["_tmp_id"]: c["id"] for c in all_c if c.get("_tmp_id")})
    final: list[dict] = []
    for c in all_c:
        c["duplicate_of"] = remap.get(c.get("duplicate_of")) if c.get("duplicate_of") else None
        c["clause_type"] = c["clause_types"][0]
        c["uncertain"] = c["confidence"] < 0.5 or sum(t not in INFORMATIONAL_TYPES for t in c["clause_types"]) >= 3  # an opening sentence rightly holds names and dates together
        c.setdefault("review_status", "pending")
        c.pop("_tmp_id", None)
        c.pop("page_corrected", None)
        final.append(Clause.model_validate(c).model_dump())

    mislabelled = [r for r in rejected if r["reason"] == "for_cause_only"]
    if len(rejected) > len(mislabelled):
        emit("warning", node="classification", message=f"{len(rejected) - len(mislabelled)} model finding(s) rejected because their evidence was not found in the document")
    if mislabelled:
        emit("note", node="classification", message=f"{len(mislabelled)} passage(s) called termination for convenience allow termination only for breach, so the label was dropped")
    return {
        "clauses": final,
        "rejected_findings": (state.get("rejected_findings") or []) + rejected,
        "reanalyze_pages": [],
    }
