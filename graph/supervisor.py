"""Supervisor: the control plane of the workflow.

``decide`` is a pure function of the state so it can be unit-tested without an LLM. Each decision is
emitted as a ``route`` event with its reason, which the Observatory displays.

Responsibilities (see docs/ARCHITECTURE.md): plan, route by dependencies, fan out independent work,
detect incomplete results and retry them (bounded), trigger bounded re-analysis from the verifier,
decide when a human must look, and refuse to produce a report that skipped verification.
"""
from __future__ import annotations

from typing import Any

from core.events import emit
from graph.state import ReviewObjective

DEFAULT_PLAN = [
    {"step": "ingest", "agents": ["document_intelligence", "security_scan"], "why": "Extract text, structure and quality; screen for injected instructions"},
    {"step": "extraction", "agents": ["cuad_model", "language_model", "classification"], "why": "Two independent readers look for the 41 CUAD categories; their findings are reconciled and grounded"},
    {"step": "analysis", "agents": ["risk_scoring", "risk", "missing", "conflicts", "protections", "retrieval", "research"], "why": "Independent analyses run in parallel; research depends on risk"},
    {"step": "verify", "agents": ["evidence_check", "verification"], "why": "Independently re-check every finding before it is shown"},
    {"step": "negotiation", "agents": ["negotiation"], "why": "Draft negotiation guidance for risky clauses"},
    {"step": "human_review", "agents": ["human_review"], "why": "Pause for a reviewer when findings are flagged"},
    {"step": "reporting", "agents": ["report", "quality_assurance"], "why": "Assemble the report, then check it before it is released"},
]

ANALYSIS_STAGES = ["risk", "missing", "conflicts", "research"]
# step -> the stage that has to be repeated if quality assurance finds the step never ran
STAGE_OF = {"classification": "classification", "risk_scoring": "risk", "risk": "risk", "missing": "missing", "conflicts": "conflicts", "retrieval": "research",
            "research": "research", "evidence_check": "verification", "verification": "verification"}


def review_reasons(state: dict, obj: ReviewObjective) -> list[str]:
    if obj.human_review == "never":
        return []
    if obj.human_review == "always":
        return ["Reviewer approval requested for every run"]
    reasons: list[str] = []
    v = state.get("verification") or {}
    if v.get("unresolved"):
        reasons.append(f"{v['unresolved']} finding{'' if v['unresolved'] == 1 else 's'} flagged by independent verification")
    unc = [c for c in state.get("clauses", []) if c.get("uncertain") and c.get("review_status", "pending") == "pending"]
    if unc:
        reasons.append(f"{len(unc)} clause{'' if len(unc) == 1 else 's'} classified with low confidence")
    if state.get("injection_findings"):
        reasons.append("Document contains text that looks like instructions to an AI")
    q = (state.get("document") or {}).get("quality", {})
    if q.get("grade") in {"poor", "unreadable"}:
        reasons.append(f"Document text quality is {q['grade']}")
    if state.get("chunk_failures"):
        reasons.append("Some page ranges could not be analysed")
    crit = [r for r in state.get("risks", []) if r["severity"] == "critical"]
    if crit:
        reasons.append(f"{len(crit)} critical finding{'' if len(crit) == 1 else 's'} to confirm")
    clash = [x for x in state.get("conflicts", []) if x["severity"] in {"high", "critical"}]
    if clash:
        reasons.append(f"{len(clash)} contradiction{'' if len(clash) == 1 else 's'} between clauses")
    return reasons


def decide(state: dict) -> tuple[Any, str, dict]:
    obj = ReviewObjective.model_validate(state.get("objective") or {})
    done = state.get("stage_done") or {}
    retries = dict(state.get("retries") or {})
    upd: dict = {}

    if not state.get("plan"):
        upd["plan"] = DEFAULT_PLAN

    if "security_scan" not in done:
        return "ingest", "no document analysis yet", upd
    if state["document"]["quality"]["grade"] == "unreadable":
        return "fail", "document has no readable text (OCR unavailable or found nothing)", {**upd, "errors": ["The document has no readable text."]}

    if "classification" not in done:
        return "extraction", "document ready; classify clauses", upd
    failed_pages = sorted({p for f in state.get("chunk_failures", []) for p in f.get("page_list", [])})
    if failed_pages and retries.get("classification", 0) < 1:
        retries["classification"] = 1
        return "extraction", f"incomplete result: {len(failed_pages)} page(s) failed; retrying once", {
            **upd, "retries": retries, "reanalyze_pages": failed_pages, "stage_done": {"__reset__": ["classification"]}}
    if not state.get("clauses") and state.get("chunk_failures"):
        return "fail", "classification failed for every page range, so no analysis is possible", {
            **upd, "errors": [
                "Clause classification failed for every page range. Check the model provider configuration and retry. First error: "
                + str((state.get("chunk_failures") or [{}])[0].get("error", "unknown"))[:300]]}

    analysis = [s for s in ANALYSIS_STAGES if s in ("risk", "missing", "conflicts") or obj.enable_research]
    if any(s not in done for s in analysis):
        return "analysis", f"parallel analysis pending: {', '.join(s for s in analysis if s not in done)}", upd

    if "verification" not in done:
        return "verify", "analysis complete; verify independently", upd
    v = state.get("verification") or {}
    loops = int(state.get("verification_loops", 0))
    if v.get("dropped_clause_ids"):
        if loops <= obj.max_verification_loops and v.get("reanalyze_pages") and retries.get("verify_reanalysis", 0) < obj.max_verification_loops:
            retries["verify_reanalysis"] = retries.get("verify_reanalysis", 0) + 1
            return "extraction", f"verifier dropped {len(v['dropped_clause_ids'])} unsupported finding(s); targeted re-analysis {retries['verify_reanalysis']}/{obj.max_verification_loops}", {
                **upd, "retries": retries, "reanalyze_pages": v["reanalyze_pages"],
                "stage_done": {"__reset__": ["classification", *ANALYSIS_STAGES, "verification"]}}
        if not retries.get("stale_recomputed"):
            retries["stale_recomputed"] = 1
            return "analysis", "re-analysis budget used; recomputing dependent analyses on the verified clause set", {
                **upd, "retries": retries, "warnings": [f"{len(v['dropped_clause_ids'])} finding(s) could not be verified and were removed."],
                "stage_done": {"__reset__": ["missing", "conflicts", "research", "verification"]}}

    if obj.enable_negotiation and "negotiation" not in done:
        return "negotiation", "verification complete; draft negotiation guidance", upd

    if "human_review" not in done:
        reasons = review_reasons(state, obj)
        if reasons:
            return "human_review", "; ".join(reasons), {**upd, "needs_review": True, "review_reasons": reasons}
        upd["needs_review"] = False

    rev = state.get("review") or {}
    if rev.get("submit_action") == "reanalyze" and rev.get("reanalyze_pages") and int(state.get("review_loops", 0)) < obj.max_review_loops:
        return "extraction", "reviewer requested re-analysis of specific pages", {
            **upd, "reanalyze_pages": rev["reanalyze_pages"], "review_loops": int(state.get("review_loops", 0)) + 1, "review": {},
            "stage_done": {"__reset__": ["classification", *ANALYSIS_STAGES, "verification", "negotiation", "human_review"]}}

    if "report" not in done:
        return "reporting", "all required stages complete", upd
    q = state.get("quality") or {}
    if q.get("missing_steps") and "report" not in q["missing_steps"] and retries.get("quality", 0) < 1:
        retries["quality"] = 1
        redo = [x for x in STAGE_OF if x in q["missing_steps"]]
        stages = sorted({STAGE_OF[x] for x in redo})
        if stages:
            return ("analysis" if set(stages) <= set(ANALYSIS_STAGES) else "verify" if stages == ["verification"] else "extraction"), \
                f"quality check found steps that never ran ({', '.join(redo)}); running them once more", {**upd, "retries": retries, "stage_done": {"__reset__": [*stages, "report"]}}
    return "END", "workflow complete" + ("" if q.get("passed", True) else "; some quality checks failed and are listed in the report"), upd


def supervisor(state: dict) -> dict:
    from core import cancel
    from core.runtime import current_node, current_workflow

    cancel.check(state["workflow_id"])
    tw, tn = current_workflow.set(state["workflow_id"]), current_node.set("supervisor")
    try:
        nxt, reason, upd = decide(state)
        emit("route", node="supervisor", next=nxt, reason=reason)
        return {**upd, "next": nxt}
    finally:
        current_workflow.reset(tw)
        current_node.reset(tn)
