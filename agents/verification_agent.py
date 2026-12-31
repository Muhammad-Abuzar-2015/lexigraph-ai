"""Independent Verification agent.

Runs after the analysis agents and trusts nothing they produced. It re-checks evidence against the
source pages, recomputes rubric scores, validates every list against its pydantic schema, looks for
contradictions and dangling references, and either drops findings that cannot be supported or asks for
a bounded targeted re-analysis. Deterministic by design: a verifier that is itself an LLM would add
another source of hallucination."""
from __future__ import annotations

import re

from pydantic import ValidationError

from agents.grounding import collapse, locate_quote
from agents.risk_rubric import score_clause
from core.events import emit
from core.logging import get_logger
from schemas.report import Clause, ConflictFinding, MissingClause, ResearchNote, RiskAssessment, VerificationIssue, VerificationReport
from tools.registry import registry

log = get_logger("legallens.verification")
_NUM = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")


def _issue(issues: list[VerificationIssue], kind: str, severity: str, target_kind: str, target_id: str, message: str, action: str = "none") -> None:
    issues.append(VerificationIssue(id=f"v-{len(issues) + 1:03d}", kind=kind, severity=severity, target_kind=target_kind,  # type: ignore[arg-type]
                                    target_id=target_id, message=message, action=action))  # type: ignore[arg-type]


def check_evidence(state: dict) -> dict:
    """First pass: is every quote really in the document, on the page it cites?"""
    doc = state["document"]
    pages = {p["page"]: p["text"] for p in doc["pages"]}
    para_page = {p["id"]: p["page"] for p in doc["paragraphs"]}
    issues: list[VerificationIssue] = []
    checked = {"clauses": 0}

    # ---- 1. clause evidence ------------------------------------------------------------------
    kept: list[dict] = []
    dropped: list[str] = []
    bad_pages: set[int] = set()
    for c in state.get("clauses", []):
        checked["clauses"] += 1
        ev = c["evidence"]
        try:
            Clause.model_validate(c)
        except ValidationError as exc:
            _issue(issues, "schema_invalid", "error", "clause", c.get("id", "?"), exc.errors()[0]["msg"], "dropped")
            dropped.append(c.get("id", "?"))
            continue
        page_text = pages.get(ev["page"])
        if page_text is None:
            _issue(issues, "page_mismatch", "error", "clause", c["id"], f"cites page {ev['page']} which does not exist", "dropped")
            dropped.append(c["id"]); bad_pages.add(ev["page"]); continue
        s, e = ev.get("char_start"), ev.get("char_end")
        offsets_ok = s is not None and e is not None and collapse(page_text[s:e]) == collapse(ev["quote"])
        if not offsets_ok:
            status, ratio, ns, ne = locate_quote(page_text, ev["quote"])
            if status == "missing":
                _issue(issues, "evidence_not_found", "error", "clause", c["id"], f"quote not found on page {ev['page']} of the source document", "dropped")
                dropped.append(c["id"]); bad_pages.add(ev["page"]); continue
            ev.update(char_start=ns, char_end=ne, status=status, match_ratio=ratio)
            _issue(issues, "evidence_fuzzy", "info", "clause", c["id"], f"evidence offsets re-resolved ({status})")
        wrong_para = [pid for pid in ev.get("paragraph_ids", []) if para_page.get(pid) != ev["page"]]
        if wrong_para:
            _issue(issues, "page_mismatch", "warning", "clause", c["id"], f"paragraph reference(s) {wrong_para} are not on page {ev['page']}", "none")
            ev["paragraph_ids"] = [p for p in ev["paragraph_ids"] if p not in wrong_para]
        if ev.get("status") == "fuzzy":
            _issue(issues, "evidence_fuzzy", "warning", "clause", c["id"], f"quote matches the source only approximately (ratio {ev.get('match_ratio')})", "flag_for_review")
        kept.append(c)
    emit("note", node="evidence_check", message=f"re-read {checked['clauses']} quote(s) against the document, {len(dropped)} could not be confirmed", checked=checked["clauses"], dropped=len(dropped))
    return {"evidence_check": {"kept": kept, "dropped": dropped, "bad_pages": sorted(bad_pages), "issues": [i.model_dump() for i in issues], "checked": checked["clauses"]}}


def verify(state: dict) -> dict:
    """Second pass: does everything built on those quotes hold up?"""
    doc = state["document"]
    ev_check = state["evidence_check"]
    kept: list[dict] = ev_check["kept"]
    dropped: list[str] = ev_check["dropped"]
    bad_pages = set(ev_check["bad_pages"])
    issues = [VerificationIssue.model_validate(i) for i in ev_check["issues"]]
    checked = {"clauses": ev_check["checked"], "risks": 0, "missing": 0, "conflicts": 0, "research": 0}
    loop = int(state.get("verification_loops", 0)) + 1
    clause_ids = {c["id"] for c in kept}
    by_id = {c["id"]: c for c in kept}

    # ---- 2. risks ---------------------------------------------------------------------------
    risks: list[dict] = []
    for r in state.get("risks", []):
        checked["risks"] += 1
        try:
            RiskAssessment.model_validate(r)
        except ValidationError as exc:
            _issue(issues, "schema_invalid", "error", "risk", r.get("clause_id", "?"), exc.errors()[0]["msg"], "dropped")
            continue
        if r["clause_id"] not in clause_ids:
            _issue(issues, "dangling_reference", "error", "risk", r["clause_id"], "risk refers to a clause that is not in the verified set", "dropped")
            continue
        quote = by_id[r["clause_id"]]["evidence"]["quote"]
        fresh = score_clause(r["clause_type"], quote)
        if not r.get("reviewer_override") and abs(fresh["score"] - r["severity_score"]) > 0.05:
            _issue(issues, "severity_mismatch", "warning", "risk", r["clause_id"], f"stored score {r['severity_score']} differs from rubric recomputation {fresh['score']}; corrected")
            r.update(severity_score=fresh["score"], severity=fresh["band"], base_score=fresh["base"], factors=[f.model_dump() for f in fresh["factors"]])
        allowed = set(_NUM.findall(quote)) | set(_NUM.findall(" ".join(f["detail"] for f in r["factors"]))) | {str(r["severity_score"]), str(int(r["severity_score"])), "10", "1", "2", "3"}
        invented = [n for n in set(_NUM.findall(r["reasoning"] + " " + r["recommended_action"])) if n not in allowed and n.strip("$%,.")]
        if invented and r.get("reasoning_source") == "llm":
            _issue(issues, "unsupported_claim", "warning", "risk", r["clause_id"], f"reasoning contains figure(s) not found in the clause: {sorted(invented)[:4]}", "flag_for_review")
            r["unsupported_figures"] = sorted(invented)[:4]
        if not r["reasoning"].strip():
            _issue(issues, "unsupported_claim", "error", "risk", r["clause_id"], "empty reasoning", "flag_for_review")
        risks.append(r)

    # ---- 3. contradictions -------------------------------------------------------------------
    types_present = {t for c in kept for t in c["clause_types"]}
    if {"Cap On Liability", "Uncapped Liability"} <= types_present:
        _issue(issues, "contradiction", "warning", "clause", "Cap On Liability/Uncapped Liability",
               "The contract appears to contain both a liability cap and an uncapped-liability clause; check whether the cap has carve-outs.", "flag_for_review")
    missing = []
    for m in state.get("missing", []):
        checked["missing"] += 1
        try:
            MissingClause.model_validate(m)
        except ValidationError as exc:
            _issue(issues, "schema_invalid", "error", "missing", m.get("clause_type", "?"), exc.errors()[0]["msg"], "dropped")
            continue
        if m["status"] == "missing" and any(m["clause_type"] in c["clause_types"] and c["confidence"] >= 0.5 for c in kept):
            _issue(issues, "contradiction", "warning", "missing", m["clause_type"], "marked missing but a confident clause of that type exists", "dropped")
            continue
        if "AI" not in m.get("suggested_clause_label", "") and m.get("suggested_clause"):
            _issue(issues, "label_missing", "error", "missing", m["clause_type"], "suggested draft lacks its disclaimer label", "dropped")
            continue
        missing.append(m)

    conflicts = []
    for x in state.get("conflicts", []):
        checked["conflicts"] += 1
        try:
            ConflictFinding.model_validate(x)
        except ValidationError as exc:
            _issue(issues, "schema_invalid", "error", "conflict", x.get("id", "?"), exc.errors()[0]["msg"], "dropped")
            continue
        if not set(x["clause_ids"]) <= clause_ids:
            _issue(issues, "dangling_reference", "error", "conflict", x["id"], "conflict references clause ids outside the verified set", "dropped")
            continue
        conflicts.append(x)

    research = []
    cited = sorted({c["chunk_id"] for n in state.get("research", []) for c in n.get("citations", []) if c.get("chunk_id")})
    known = set(registry.call("validate_citations", {"chunk_ids": cited}, {"read_knowledge"})["valid"]) if cited else set()
    for n in state.get("research", []):
        checked["research"] += 1
        try:
            ResearchNote.model_validate(n)
        except ValidationError as exc:
            _issue(issues, "schema_invalid", "error", "research", n.get("clause_id", "?"), exc.errors()[0]["msg"], "dropped")
            continue
        if n["clause_id"] not in clause_ids:
            _issue(issues, "dangling_reference", "warning", "research", n["clause_id"], "research for an unverified clause removed", "dropped")
            continue
        good = [c for c in n["citations"] if c["chunk_id"] in known]
        if len(good) != len(n["citations"]):
            _issue(issues, "unsupported_claim", "warning", "research", n["clause_id"], "citation(s) referring to unknown knowledge chunks removed", "dropped")
            n["citations"] = good
        research.append(n)

    # ---- 4. missing information --------------------------------------------------------------
    q = doc["quality"]
    if q["grade"] in {"poor", "unreadable"}:
        _issue(issues, "missing_information", "warning", "document", "quality", f"Document text quality is {q['grade']}; findings may be incomplete.", "flag_for_review")
    if state.get("chunk_failures"):
        _issue(issues, "missing_information", "warning", "document", "chunks", "Some page ranges could not be classified by the model.", "flag_for_review")
    if not kept:
        _issue(issues, "missing_information", "error", "document", "clauses", "No verifiable clauses were found in the document.", "flag_for_review")
    if state.get("injection_findings"):
        _issue(issues, "injection_suspected", "warning", "document", "text", f"{len(state['injection_findings'])} passage(s) look like instructions aimed at an AI; they were treated as data only.", "flag_for_review")

    errors_left = [i for i in issues if i.severity == "error" and i.action != "dropped"]
    reanalyze = sorted(bad_pages) if dropped else []
    report = VerificationReport(passed=not errors_left, loop=loop, checked=checked, issues=issues, reanalyze_pages=reanalyze,
                                dropped_clause_ids=dropped, unresolved=len([i for i in issues if i.action == "flag_for_review"]))
    emit("note", node="verification", message=f"loop {loop}: checked {checked} items, {len(issues)} issue(s), {len(dropped)} unsupported finding(s) dropped", checked=checked, issues=len(issues), dropped=len(dropped), loop=loop)
    rejected = (state.get("rejected_findings") or []) + [
        {"quote": next((c["evidence"]["quote"][:200] for c in state.get("clauses", []) if c.get("id") == d), ""), "page": None, "reason": "verification_failed", "labels": []}
        for d in dropped
    ]
    return {"clauses": kept, "risks": risks, "missing": missing, "conflicts": conflicts, "research": research,
            "verification": report.model_dump(), "verification_loops": loop, "reanalyze_pages": reanalyze, "rejected_findings": rejected}

