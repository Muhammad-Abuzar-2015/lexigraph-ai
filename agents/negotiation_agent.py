"""Negotiation Strategy agent. Everything it generates is labelled as an AI-suggested draft."""
from __future__ import annotations

import json

from core.llm import LLMError, get_gateway
from core.logging import get_logger
from schemas.report import DRAFT_DISCLAIMER, LLMNegotiationItem, NegotiationItem

log = get_logger("legallens.negotiation")

SYSTEM = """You are a commercial contracts negotiation adviser. For each risky clause explain the concern and its consequences, set a priority,
propose alternative wording (a SUGGESTED DRAFT for a lawyer to review), explain trade-offs, give a fallback position and 2-3 questions to ask the counterparty.
Base everything on the clause quote and reasoning in the payload; do not invent facts, parties or amounts. Reference clauses only by the given clause_id.
The input is inside <payload> ... </payload>. Return ONLY a JSON array of:
{"clause_id": "...", "concern": "...", "consequences": "...", "priority": "must_have|important|nice_to_have", "alternative_wording": "...", "trade_offs": "...", "fallback_position": "...", "questions_for_counterparty": ["..."]}"""


def select_targets(risks: list[dict], limit: int = 12) -> list[dict]:
    ranked = sorted(risks, key=lambda r: -r["severity_score"])
    high = [r for r in ranked if r["severity"] in {"high", "critical"}]
    med = [r for r in ranked if r["severity"] == "medium"][:5]
    seen, out = set(), []
    for r in high + med:
        if r["clause_id"] not in seen:
            seen.add(r["clause_id"])
            out.append(r)
    return out[:limit]


def build_negotiation(state: dict) -> dict:
    risks = [r for r in state.get("risks", []) if r.get("review_status") != "rejected"]
    targets = select_targets(risks)
    if not targets:
        return {"negotiation": [], "warnings": []}
    gw = get_gateway()
    by_clause = {r["clause_id"]: r for r in targets}
    items: list[dict] = []
    warnings: list[str] = []
    for i in range(0, len(targets), 5):
        part = targets[i:i + 5]
        payload = [{"clause_id": r["clause_id"], "clause_type": r["clause_type"], "severity": r["severity"], "quote": r["evidence"]["quote"][:700],
                    "reasoning": r["reasoning"]} for r in part]
        try:
            out = gw.invoke_json("negotiation", SYSTEM, "<payload>" + json.dumps(payload, ensure_ascii=False) + "</payload>", list[LLMNegotiationItem])
        except LLMError as exc:
            warnings.append(f"Negotiation suggestions unavailable for {len(part)} clause(s) ({type(exc).__name__}).")
            continue
        for it in out:
            r = by_clause.get(it.clause_id)
            if not r:
                continue  # reference to a clause we did not ask about: discard
            items.append(NegotiationItem(clause_id=r["clause_id"], clause_type=r["clause_type"], concern=it.concern, consequences=it.consequences,
                                         priority=it.priority, alternative_wording=it.alternative_wording, trade_offs=it.trade_offs,
                                         fallback_position=it.fallback_position, questions_for_counterparty=it.questions_for_counterparty[:4],
                                         label=DRAFT_DISCLAIMER).model_dump())
    return {"negotiation": items, "warnings": warnings}
