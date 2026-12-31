"""Applies a human reviewer's decision to graph state and records it as feedback.

Decisions never change a production model. They are stored in ``feedback_events`` as a dataset for
future *evaluation*; only a second human confirmation (``verified``) makes a row usable as a label."""
from __future__ import annotations

import json
from typing import Literal, Optional

from pydantic import BaseModel, Field

from agents.cuad import CUAD_TYPES
from agents.risk_rubric import RECOMMENDED_ACTION, band, score_clause
from core.events import emit
from database.connection import SessionLocal
from database.models import FeedbackEvent


class ClauseDecision(BaseModel):
    action: Literal["approve", "reject", "edit"]
    clause_types: Optional[list[str]] = None
    note: str = ""


class RiskDecision(BaseModel):
    action: Literal["approve", "reject", "override"]
    severity_score: Optional[float] = Field(None, ge=0, le=10)
    note: str = ""


class SimpleDecision(BaseModel):
    action: Literal["approve", "reject"]
    note: str = ""


class ReviewDecision(BaseModel):
    reviewer: str = "local"
    submit_action: Literal["submit", "reanalyze"] = "submit"
    clauses: dict[str, ClauseDecision] = Field(default_factory=dict)
    risks: dict[str, RiskDecision] = Field(default_factory=dict)
    negotiation: dict[str, SimpleDecision] = Field(default_factory=dict)
    approve_all_remaining: bool = False
    reanalyze_pages: list[int] = Field(default_factory=list)
    note: str = ""


def _fb(workflow_id: str, reviewer: str, kind: str, target: str, action: str, original: dict, corrected: dict, note: str) -> None:
    with SessionLocal() as db:
        db.add(FeedbackEvent(workflow_id=workflow_id, reviewer=reviewer, target_kind=kind, target_id=target, action=action,
                             original_json=json.dumps(original, default=str), corrected_json=json.dumps(corrected, default=str), note=note))
        db.commit()


def apply_review(state: dict, decision: ReviewDecision) -> dict:
    wf = state["workflow_id"]
    clauses = [dict(c) for c in state.get("clauses", [])]
    risks = [dict(r) for r in state.get("risks", [])]
    nego = [dict(n) for n in state.get("negotiation", [])]
    summary = {"approved": 0, "rejected": 0, "edited": 0, "overridden": 0}
    clause_by_id = {c["id"]: c for c in clauses}

    for cid, d in decision.clauses.items():
        c = clause_by_id.get(cid)
        if not c:
            continue
        orig = {"clause_types": c["clause_types"], "review_status": c.get("review_status")}
        if d.action == "approve":
            c["review_status"] = "approved"; summary["approved"] += 1
        elif d.action == "reject":
            c["review_status"] = "rejected"; summary["rejected"] += 1
        elif d.action == "edit" and d.clause_types:
            types = [t for t in d.clause_types if t in CUAD_TYPES]
            if types:
                c["clause_types"], c["clause_type"], c["review_status"], c["uncertain"] = types, types[0], "edited", False
                summary["edited"] += 1
                # re-score deterministically for the corrected type
                risks = [r for r in risks if r["clause_id"] != cid]
                for t in types:
                    res = score_clause(t, c["evidence"]["quote"])
                    if res["informational"]:
                        continue
                    from agents.risk_rubric import RUBRIC_VERSION
                    risks.append({"clause_id": cid, "clause_type": t, "domain": res["domain"], "severity_score": res["score"], "severity": res["band"],
                                  "base_score": res["base"], "factors": [f.model_dump() for f in res["factors"]], "likelihood": res["likelihood"], "likelihood_basis": res["likelihood_basis"], "confidence": 1.0,
                                  "evidence": c["evidence"], "reasoning": f"Re-scored after reviewer corrected the clause type to {t}.",
                                  "recommended_action": RECOMMENDED_ACTION.get(res["domain"], RECOMMENDED_ACTION["commercial"]),
                                  "reasoning_source": "rubric", "rubric_version": RUBRIC_VERSION, "reviewer_override": None, "review_status": "pending"})
        _fb(wf, decision.reviewer, "clause", cid, d.action, orig, {"clause_types": c["clause_types"]}, d.note)
        emit("review_action", node="human_review", target=cid, kind="clause", action=d.action)

    rejected_clause_ids = {c["id"] for c in clauses if c.get("review_status") == "rejected"}
    for r in risks:
        if r["clause_id"] in rejected_clause_ids:
            r["review_status"] = "rejected"
    for cid, d in decision.risks.items():
        for r in [x for x in risks if x["clause_id"] == cid]:
            orig = {"severity_score": r["severity_score"], "severity": r["severity"]}
            if d.action == "approve":
                r["review_status"] = "approved"; summary["approved"] += 1
            elif d.action == "reject":
                r["review_status"] = "rejected"; summary["rejected"] += 1
            elif d.action == "override" and d.severity_score is not None:
                r["reviewer_override"] = {"original_score": r["severity_score"], "original_severity": r["severity"], "reviewer": decision.reviewer, "note": d.note}
                r["severity_score"], r["severity"] = d.severity_score, band(d.severity_score)
                r["review_status"] = "edited"; summary["overridden"] += 1
            _fb(wf, decision.reviewer, "risk", cid, d.action, orig, {"severity_score": r["severity_score"], "severity": r["severity"]}, d.note)
            emit("review_action", node="human_review", target=cid, kind="risk", action=d.action)
    for cid, d in decision.negotiation.items():
        for n in nego:
            if n["clause_id"] == cid:
                n["review_status"] = "approved" if d.action == "approve" else "rejected"
                _fb(wf, decision.reviewer, "negotiation", cid, d.action, {}, {"review_status": n["review_status"]}, d.note)
                emit("review_action", node="human_review", target=cid, kind="negotiation", action=d.action)
    if decision.approve_all_remaining:
        for c in clauses:
            if c.get("review_status", "pending") == "pending":
                c["review_status"] = "approved"; summary["approved"] += 1
        for r in risks:
            if r.get("review_status", "pending") == "pending":
                r["review_status"] = "approved"
    return {"clauses": clauses, "risks": risks, "negotiation": nego,
            "review": {"reviewer": decision.reviewer, "submit_action": decision.submit_action, "summary": summary, "note": decision.note,
                       "reanalyze_pages": decision.reanalyze_pages}}
