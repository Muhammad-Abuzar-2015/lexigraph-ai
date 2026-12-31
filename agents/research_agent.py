"""Legal Research / RAG agent.

Retrieves (a) similar annotated CUAD examples and (b) operator-provided jurisdiction sources for the
riskiest clauses. Summaries may only cite chunks that were actually retrieved. If the governing law is
known but no verified source is configured, the note says so explicitly - no statutes, cases or
citations are ever generated."""
from __future__ import annotations

import json
import re

from pydantic import BaseModel

from core.events import emit
from core.llm import LLMError, get_gateway
from core.logging import get_logger
from rag.store import get_kb
from schemas.report import Citation, LLMResearchSummary, ResearchNote
from tools.registry import registry

log = get_logger("legallens.research")
GRANTS = {"read_knowledge"}

SYSTEM = """You summarise how comparable contract clauses are typically worded, using ONLY the numbered passages in the payload.
Cite the chunk_id of every passage you rely on. Do not state any statute, case name or legal rule that is not in the passages.
If the passages are not relevant, say so. The input is inside <payload> ... </payload>.
Return ONLY JSON: {"summary": "...", "cited_chunk_ids": ["..."]}"""


def _jurisdiction_code(law: str | None) -> str | None:
    if not law:
        return None
    return re.sub(r"[^a-z0-9_-]", "", law.lower().replace(" ", "_")) or None


PLAN_SYSTEM = """You plan the research for a contract review. Choose which tools to call for each clause, using only the tools listed.
Use search_knowledge with collection "cuad_library" to see how comparable clauses are worded. Use lookup_legal_source only when
"jurisdiction_sources" is true. The input is inside <payload> ... </payload>.
Return ONLY a JSON array: [{"clause_id": "...", "tool": "...", "reason": "..."}]"""


class ToolChoice(BaseModel):
    clause_id: str
    tool: str
    reason: str = ""


def _targets(state: dict) -> list[dict]:
    risks = sorted(state.get("risks", []), key=lambda r: -r["severity_score"])
    return [r for r in risks if r["severity"] in {"medium", "high", "critical"}][:8]


def _law(state: dict) -> str | None:
    return (state.get("document", {}).get("metadata", {}) or {}).get("governing_law") or state.get("objective", {}).get("jurisdiction")


def choose_tools(targets: list[dict], has_sources: bool) -> tuple[list[ToolChoice], str]:
    """Let the model pick from the tools this agent is permitted to use. Anything outside that list is thrown away."""
    menu = {t["name"]: t["description"] for t in registry.available_to(GRANTS) if t["name"] in {"search_knowledge", "lookup_legal_source"}}
    default = [ToolChoice(clause_id=r["clause_id"], tool=t, reason="standard research step") for r in targets
               for t in (["search_knowledge", "lookup_legal_source"] if has_sources else ["search_knowledge"])]
    payload = {"tools": menu, "jurisdiction_sources": has_sources,
               "clauses": [{"clause_id": r["clause_id"], "clause_type": r["clause_type"], "severity": r["severity"], "quote": r["evidence"]["quote"][:300]} for r in targets]}
    try:
        picked = get_gateway().invoke_json("plan_research", PLAN_SYSTEM, "<payload>" + json.dumps(payload, ensure_ascii=False) + "</payload>", list[ToolChoice])
    except LLMError:
        return default, "default plan (the model's plan was unavailable)"
    ids = {r["clause_id"] for r in targets}
    ok = {(c.clause_id, c.tool): c for c in picked if c.clause_id in ids and c.tool in menu and (has_sources or c.tool != "lookup_legal_source")}
    if len(picked) != len(ok):
        emit("warning", node="retrieval", message=f"{len(picked) - len(ok)} tool choice(s) outside the permitted list were ignored")
    return (list(ok.values()), "chosen by the model") if ok else (default, "default plan (the model chose nothing usable)")


def retrieve(state: dict) -> dict:
    """Pick tools, run them, keep every passage they return. No text is generated here."""
    targets, law = _targets(state), _law(state)
    code = _jurisdiction_code(law)
    has_sources = bool(code and get_kb().get(f"jurisdiction:{code}"))
    if not targets:
        return {"retrieved": {}}
    plan, how = choose_tools(targets, has_sources)
    emit("note", node="retrieval", message=f"{len(plan)} tool call(s) planned for {len(targets)} clause(s): {how}", tools=sorted({c.tool for c in plan}))
    by_id, out = {r["clause_id"]: r for r in targets}, {}
    for c in plan:
        r = by_id[c.clause_id]
        quote = r["evidence"]["quote"]
        slot = out.setdefault(c.clause_id, {"examples": [], "sources": []})
        if c.tool == "search_knowledge":
            res = registry.call("search_knowledge", {"query": quote[:500], "collection": "cuad_library", "clause_type": r["clause_type"], "k": 4}, GRANTS)
            slot["examples"] = [h for h in res["hits"] if h["text"].strip()[:60] != quote.strip()[:60]]
        else:
            res = registry.call("lookup_legal_source", {"jurisdiction": law or "", "query": f"{r['clause_type']} {quote[:300]}", "k": 3}, GRANTS)
            slot["sources"] = res["hits"] if res["available"] else []
    return {"retrieved": out}


def research_clauses(state: dict) -> dict:
    """Summarise what was retrieved. A citation can only point at a passage that ``retrieve`` returned."""
    law, retrieved = _law(state), state.get("retrieved") or {}
    code = _jurisdiction_code(law)
    notes: list[dict] = []
    warnings: list[str] = []
    gw = get_gateway()
    for r in _targets(state):
        got = retrieved.get(r["clause_id"], {"examples": [], "sources": []})
        citations = [Citation(source_id=h["source_id"], source_name=h["source_name"], chunk_id=h["chunk_id"], score=h["score"], verified=False,
                              jurisdiction=None, snippet=h["text"][:300]) for h in got["examples"]]
        j_status = "not_applicable"
        limitation = "CUAD examples show how clauses are worded in other contracts. They are not legal authority."
        if code:
            if got["sources"]:
                j_status = "source_available"
                citations += [Citation(source_id=h["source_id"], source_name=h["source_name"], chunk_id=h["chunk_id"], score=h["score"], verified=bool(h["metadata"].get("verified")),
                                       jurisdiction=h["metadata"].get("jurisdiction"), snippet=h["text"][:300]) for h in got["sources"]]
            else:
                j_status = "no_source_configured"
                limitation += f" No verified legal source is configured for '{law}', so no statutory or case-law analysis was performed."
        summary = "No comparable annotated examples were retrieved."
        cited_ids: list[str] = []
        if citations:
            payload = {"clause_type": r["clause_type"], "chunks": [{"chunk_id": c.chunk_id, "source": c.source_name, "text": c.snippet} for c in citations]}
            try:
                out = gw.invoke_json("research_summary", SYSTEM, "<payload>" + json.dumps(payload, ensure_ascii=False) + "</payload>", LLMResearchSummary)
                summary, cited_ids = out.summary, out.cited_chunk_ids
            except LLMError as exc:
                warnings.append(f"Research summary unavailable for {r['clause_id']} ({type(exc).__name__}).")
                summary = "Retrieved passages are listed below; no summary could be generated."
        valid = {c.chunk_id for c in citations}
        cited = [c for c in citations if c.chunk_id in set(cited_ids) & valid] or citations[:3]
        if set(cited_ids) - valid:
            emit("warning", node="research", message="model cited chunks that were not retrieved; citations restricted to retrieved passages")
        notes.append(ResearchNote(clause_id=r["clause_id"], summary=summary, citations=cited, jurisdiction_status=j_status, limitations=limitation).model_dump())  # type: ignore[arg-type]
    return {"research": notes, "warnings": warnings}
