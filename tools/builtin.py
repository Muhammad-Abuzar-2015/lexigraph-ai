"""Built-in tools. Importing this module registers them on the global registry."""
from __future__ import annotations

import json
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from agents.document_agent import analyze_pdf, extract_basic_metadata, ocr_page, tesseract_available
from agents.grounding import locate_quote
from agents.risk_rubric import score_clause
from core.security import scan_for_injection
from cuad.extractor import get_extractor
from database.connection import SessionLocal
from database.models import Workflow
from rag.store import build_context, get_kb
from schemas.report import PageText
from tools.registry import ToolError, ToolSpec, registry

PERMS = {
    "doc": "read_document",
    "kb": "read_knowledge",
    "reports": "read_reports",
    "render": "render_report",
}


# ------------------------------------------------------------------------------ parse_pdf
class ParsePdfIn(BaseModel):
    path: str


class ParsePdfOut(BaseModel):
    pages: list[dict]
    paragraphs: list[dict]
    tables: list[dict]
    quality: dict
    metadata: dict


def _parse_pdf(a: ParsePdfIn) -> dict:
    return analyze_pdf(a.path).dump()


# ---------------------------------------------------------------------------- verify_quote
class VerifyQuoteIn(BaseModel):
    page_text: str
    quote: str = Field(min_length=1)


class VerifyQuoteOut(BaseModel):
    status: str
    ratio: float
    start: Optional[int] = None
    end: Optional[int] = None


def _verify_quote(a: VerifyQuoteIn) -> dict:
    status, ratio, s, e = locate_quote(a.page_text, a.quote)
    return {"status": status, "ratio": ratio, "start": s, "end": e}


# --------------------------------------------------------------------------- score_risk
class ScoreRiskIn(BaseModel):
    clause_type: str
    text: str


class ScoreRiskOut(BaseModel):
    base: float
    score: float
    band: str
    domain: str
    informational: bool
    factors: list[dict]
    likelihood: Optional[str] = None
    likelihood_basis: str = ""


def _score_risk(a: ScoreRiskIn) -> dict:
    r = score_clause(a.clause_type, a.text)
    r["factors"] = [f.model_dump() for f in r["factors"]]
    return r


# -------------------------------------------------------------------------- financial terms
class FinancialIn(BaseModel):
    text: str


class FinancialOut(BaseModel):
    amounts: list[str]
    percentages: list[str]
    durations: list[str]


_AMT = re.compile(r"(?:US\$|USD|\$|€|£)\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:million|billion|thousand|[mMkK]))?|\b\d[\d,]*(?:\.\d+)?\s?(?:dollars|USD|euros|EUR|GBP)\b")
_PCT = re.compile(r"\b\d+(?:\.\d+)?\s?(?:%|percent|per cent)")
_DUR = re.compile(r"\b(?:\w+\s)?\(?\d{1,3}\)?\s*(?:business |calendar )?(?:days?|weeks?|months?|years?)\b", re.I)


def extract_financial_terms(text: str) -> dict:
    uniq = lambda xs: list(dict.fromkeys(x.strip() for x in xs))  # noqa: E731
    return {"amounts": uniq(_AMT.findall(text)), "percentages": uniq(_PCT.findall(text)), "durations": uniq(_DUR.findall(text))}


def _financial(a: FinancialIn) -> dict:
    return extract_financial_terms(a.text)


# ------------------------------------------------------------------------- injection scan
class ScanIn(BaseModel):
    pages: list[dict]


class ScanOut(BaseModel):
    findings: list[dict]


def _scan(a: ScanIn) -> dict:
    return {"findings": scan_for_injection(a.pages)}


# ------------------------------------------------------------------ knowledge-base search
class SearchIn(BaseModel):
    query: str
    collection: str = "cuad_library"
    clause_type: Optional[str] = None
    k: int = Field(5, ge=1, le=10)


class SearchOut(BaseModel):
    available: bool
    collection: str
    verified_collection: bool
    hits: list[dict]
    context: str = ""


def _search(a: SearchIn) -> dict:
    col = get_kb().get(a.collection)
    if col is None or not col.chunks:
        return {"available": False, "collection": a.collection, "verified_collection": False, "hits": [], "context": ""}
    flt = {"clause_type": a.clause_type} if a.clause_type and a.collection == "cuad_library" else None
    hits = col.search(a.query, a.k, metadata_filter=flt)
    context, _ = build_context(hits)
    return {
        "available": True, "collection": a.collection, "verified_collection": col.verified, "context": context,
        "hits": [{"chunk_id": c.chunk_id, "source_id": c.source_id, "source_name": c.source_name, "score": round(s, 4),
                  "text": c.text, "metadata": c.metadata} for c, s in hits],
    }


class JurisdictionIn(BaseModel):
    jurisdiction: str
    query: str
    k: int = Field(3, ge=1, le=6)


def _jurisdiction(a: JurisdictionIn) -> dict:
    code = re.sub(r"[^a-z0-9_-]", "", a.jurisdiction.lower().replace(" ", "_"))
    out = _search(SearchIn(query=a.query, collection=f"jurisdiction:{code}", k=a.k))
    return out


# --------------------------------------------------------------------- local CUAD model
class ExtractIn(BaseModel):
    text: str = Field(min_length=1, max_length=5_000_000)


class ExtractOut(BaseModel):
    model: str
    findings: list[dict]


def _extract(a: ExtractIn) -> dict:
    ex = get_extractor()
    if ex is None:
        return {"model": "none", "findings": []}
    return {"model": ex.name, "findings": [
        {"category": p.category, "start": p.start, "end": p.end, "text": p.text, "score": round(p.score, 4), "threshold": ex.thresholds.get(p.category, 0.5),
         "validation_precision": ex.quality.get(p.category, {}).get("precision", 0.0)} for p in ex.findings(a.text)]}


# ------------------------------------------------------------------------------- one page OCR
class OcrIn(BaseModel):
    path: str
    page: int = Field(ge=1)


class OcrOut(BaseModel):
    available: bool
    text: str


def _ocr(a: OcrIn) -> dict:
    if not tesseract_available():
        return {"available": False, "text": ""}
    return {"available": True, "text": ocr_page(a.path, a.page - 1)}


# ---------------------------------------------------------------------- search inside a review
class ClauseSearchIn(BaseModel):
    workflow_id: str
    query: str = Field(min_length=2, max_length=300)
    limit: int = Field(10, ge=1, le=50)


class ClauseSearchOut(BaseModel):
    hits: list[dict]


def _load_report(workflow_id: str) -> dict:
    with SessionLocal() as db:
        wf = db.get(Workflow, workflow_id)
        if wf is None or not wf.report_json:
            raise ToolError("no finished review with that id")
        return json.loads(wf.report_json)


def _clause_search(a: ClauseSearchIn) -> dict:
    words = {w for w in re.findall(r"[a-z]{3,}", a.query.lower())}
    hits = []
    for c in _load_report(a.workflow_id)["clauses"]:
        text = (" ".join(c["clause_types"]) + " " + c["evidence"]["quote"]).lower()
        n = sum(w in text for w in words)
        if n:
            hits.append({"clause_id": c["id"], "clause_types": c["clause_types"], "page": c["evidence"]["page"], "quote": c["evidence"]["quote"][:600], "matched_words": n})
    return {"hits": sorted(hits, key=lambda h: -h["matched_words"])[:a.limit]}


# ------------------------------------------------------------------------------- comparison
class CompareIn(BaseModel):
    workflow_a: str
    workflow_b: str


class CompareOut(BaseModel):
    comparison: dict


def _compare(a: CompareIn) -> dict:
    from api.compare import compare_reports

    return {"comparison": compare_reports(_load_report(a.workflow_a), _load_report(a.workflow_b))}


# ------------------------------------------------------------------------------------ report
class RenderIn(BaseModel):
    report: dict
    format: Literal["pdf", "json"] = "pdf"


class RenderOut(BaseModel):
    bytes: int


def _render(a: RenderIn) -> dict:
    if a.format == "json":
        return {"bytes": len(json.dumps(a.report, ensure_ascii=False).encode())}
    from reports.pdf_report import render_pdf

    return {"bytes": len(render_pdf(a.report))}


# ---------------------------------------------------------------------------------- citations
class CitationsIn(BaseModel):
    chunk_ids: list[str] = Field(max_length=500)


class CitationsOut(BaseModel):
    valid: list[str]
    unknown: list[str]


def _citations(a: CitationsIn) -> dict:
    kb, known = get_kb(), set()
    for name in ["cuad_library", "general", *(f"jurisdiction:{j}" for j in kb.available_jurisdictions())]:
        col = kb.get(name)
        if col:
            known.update(c.chunk_id for c in col.chunks)
    return {"valid": [c for c in a.chunk_ids if c in known], "unknown": [c for c in a.chunk_ids if c not in known]}


# ------------------------------------------------------------------------ metadata and status
class MetadataIn(BaseModel):
    pages: list[dict]


class MetadataOut(BaseModel):
    metadata: dict


def _metadata(a: MetadataIn) -> dict:
    return {"metadata": extract_basic_metadata([PageText.model_validate(p) for p in a.pages[:5]])}


class StatusIn(BaseModel):
    workflow_id: str


class StatusOut(BaseModel):
    status: str
    current_node: str
    steps_completed: list[str]
    error: str


def _status(a: StatusIn) -> dict:
    from core.events import fetch_events

    with SessionLocal() as db:
        wf = db.get(Workflow, a.workflow_id)
        if wf is None:
            raise ToolError("no review with that id")
        out = {"status": wf.status, "current_node": wf.current_node or "", "error": wf.error or ""}
    done = list(dict.fromkeys(e["node"] for e in fetch_events(a.workflow_id, 0, 100000) if e["type"] == "node_completed"))
    return {**out, "steps_completed": done}


def register_all() -> None:
    specs = [
        ToolSpec("parse_pdf", "Extract pages, paragraphs, tables and quality metrics from a PDF.", ParsePdfIn, ParsePdfOut, _parse_pdf,
                 frozenset({PERMS["doc"]}), timeout_s=300, max_calls_per_run=3),
        ToolSpec("verify_quote", "Check that a quote literally appears in page text and return its offsets.", VerifyQuoteIn, VerifyQuoteOut,
                 _verify_quote, frozenset({PERMS["doc"]}), timeout_s=20, max_calls_per_run=100000, quiet=True),
        ToolSpec("score_clause_risk", "Apply the documented risk rubric to a clause (deterministic).", ScoreRiskIn, ScoreRiskOut, _score_risk,
                 frozenset(), timeout_s=10, max_calls_per_run=100000, quiet=True),
        ToolSpec("extract_financial_terms", "Extract amounts, percentages and durations from text.", FinancialIn, FinancialOut, _financial,
                 frozenset({PERMS["doc"]}), timeout_s=10, max_calls_per_run=100000, quiet=True),
        ToolSpec("scan_prompt_injection", "Flag document text that looks like instructions to an AI.", ScanIn, ScanOut, _scan,
                 frozenset({PERMS["doc"]}), timeout_s=30, max_calls_per_run=5),
        ToolSpec("search_knowledge", "Hybrid search (keywords, vectors, rerank) over one knowledge collection: CUAD examples or general guidance.", SearchIn, SearchOut,
                 _search, frozenset({PERMS["kb"]}), timeout_s=90, max_calls_per_run=200),
        ToolSpec("lookup_legal_source", "Search operator-provided jurisdiction sources. Reports unavailability instead of guessing.",
                 JurisdictionIn, SearchOut, _jurisdiction, frozenset({PERMS["kb"]}), timeout_s=60, max_calls_per_run=200),
        ToolSpec("extract_cuad_clauses", "Find passages for the 41 CUAD categories with the model trained on CUAD. Runs on this computer.", ExtractIn, ExtractOut, _extract,
                 frozenset({PERMS["doc"]}), timeout_s=600, max_calls_per_run=20),
        ToolSpec("ocr_page", "Read the text of one scanned page with Tesseract.", OcrIn, OcrOut, _ocr, frozenset({PERMS["doc"]}), timeout_s=120, max_calls_per_run=300),
        ToolSpec("search_contract", "Search the clauses found in one finished review.", ClauseSearchIn, ClauseSearchOut, _clause_search, frozenset({PERMS["reports"]}), timeout_s=20),
        ToolSpec("compare_contracts", "Compare two finished reviews clause by clause.", CompareIn, CompareOut, _compare, frozenset({PERMS["reports"]}), timeout_s=60),
        ToolSpec("render_report", "Produce the report file and return its size.", RenderIn, RenderOut, _render, frozenset({PERMS["render"]}), timeout_s=120, max_calls_per_run=10),
        ToolSpec("validate_citations", "Check that cited passages exist in the knowledge collections.", CitationsIn, CitationsOut, _citations, frozenset({PERMS["kb"]}), timeout_s=60, max_calls_per_run=20),
        ToolSpec("document_metadata", "Read title, parties, date and governing law from the first pages.", MetadataIn, MetadataOut, _metadata, frozenset({PERMS["doc"]}), timeout_s=20, max_calls_per_run=20),
        ToolSpec("workflow_status", "Where a review stands and which steps have finished.", StatusIn, StatusOut, _status, frozenset({PERMS["reports"]}), timeout_s=10),
    ]
    for s in specs:
        try:
            registry.register(s)
        except ValueError:
            pass


register_all()
