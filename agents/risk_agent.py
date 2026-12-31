"""Risk Intelligence agent.

Scores come from the documented rubric (``agents/risk_rubric.py``), never from the LLM. The LLM only
writes the human-readable reasoning and recommended action; if it fails we fall back to rubric text and
say so (``reasoning_source = "rubric"``)."""
from __future__ import annotations

import json

from agents.cuad import INFORMATIONAL_TYPES
from agents.risk_rubric import RECOMMENDED_ACTION, RUBRIC_VERSION
from core.events import emit
from core.llm import LLMError, get_gateway
from core.logging import get_logger
from schemas.report import Evidence, LLMRiskNarrative, RiskAssessment
from tools.registry import registry

log = get_logger("legallens.risk")
GRANTS = {"read_document"}

SYSTEM = """You are a legal risk analyst. For each clause, explain in 1-3 sentences why the stated severity was assigned,
using ONLY the clause quote and the listed rubric factors, and recommend one concrete next action.
Do not change the severity or invent facts that are not in the quote.
The input is inside <payload> ... </payload>. Return ONLY a JSON array:
[{"clause_id": "...", "reasoning": "...", "recommended_action": "..."}]"""


def score_risks(state: dict) -> dict:
    """Rate every clause with the rubric. No model is involved in a number."""
    clauses = [c for c in state.get("clauses", []) if not c.get("duplicate_of") and c.get("review_status") != "rejected"]
    scored: list[dict] = []
    for c in clauses:
        for ctype in c["clause_types"]:
            if ctype in INFORMATIONAL_TYPES and len(c["clause_types"]) > 1:
                continue
            r = registry.call("score_clause_risk", {"clause_type": ctype, "text": c["evidence"]["quote"]}, GRANTS)
            if not r["informational"]:
                scored.append({**r, "clause_type": ctype, "clause_id": c["id"]})
    emit("note", node="risk_scoring", message=f"scored {len(scored)} clause(s) with the deterministic rubric (no model involved in the score)", scored=len(scored))
    return {"risk_scores": scored}


def assess_risks(state: dict) -> dict:
    """Explain the ratings. The language model may word the reasoning; it cannot change a score."""
    by_id = {c["id"]: c for c in state.get("clauses", [])}
    scored = [(by_id[r["clause_id"]], r) for r in state.get("risk_scores", []) if r["clause_id"] in by_id]
    assessments: list[dict] = []

    narratives: dict[str, LLMRiskNarrative] = {}
    warnings: list[str] = []
    if scored:
        gw = get_gateway()
        for i in range(0, len(scored), 8):
            part = scored[i:i + 8]
            payload = [{"clause_id": f"{c['id']}|{r['clause_type']}", "clause_type": r["clause_type"], "quote": c["evidence"]["quote"][:700],
                        "severity": r["band"], "severity_score": r["score"], "factors": r["factors"]} for c, r in part]
            try:
                out = gw.invoke_json("risk_narrative", SYSTEM, f"<payload>\n{json.dumps(payload, ensure_ascii=False)}\n</payload>", list[LLMRiskNarrative])
                for n in out:
                    narratives[n.clause_id] = n
            except LLMError as exc:
                warnings.append(f"Risk narratives unavailable for a batch of {len(part)} clause(s) ({type(exc).__name__}); rubric text used instead.")
                emit("warning", node="risk", message=warnings[-1])

    for c, r in scored:
        key = f"{c['id']}|{r['clause_type']}"
        n = narratives.get(key)
        if n and n.reasoning.strip():
            reasoning, action, source = n.reasoning.strip(), n.recommended_action.strip() or RECOMMENDED_ACTION.get(r["domain"], ""), "llm"
        else:
            facts = "; ".join(f["detail"] for f in r["factors"]) or "no aggravating or mitigating wording detected"
            reasoning = f"Rubric rating {r['score']}/10 ({r['band']}) for {r['clause_type']}: base {r['base']}; {facts}."
            action, source = RECOMMENDED_ACTION.get(r["domain"], RECOMMENDED_ACTION["commercial"]), "rubric"
        assessments.append(RiskAssessment(
            clause_id=c["id"], clause_type=r["clause_type"], domain=r["domain"], severity_score=r["score"], severity=r["band"],
            base_score=r["base"], factors=r["factors"], likelihood=r["likelihood"], likelihood_basis=r["likelihood_basis"], confidence=c["confidence"],
            evidence=Evidence.model_validate(c["evidence"]), reasoning=reasoning, recommended_action=action,
            reasoning_source=source, rubric_version=RUBRIC_VERSION,
        ).model_dump())  # type: ignore[arg-type]
    return {"risks": assessments, "warnings": warnings}
