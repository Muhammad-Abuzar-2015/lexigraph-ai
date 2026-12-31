"""Report assembly. Deterministic: no LLM is involved in the numbers, counts or the executive summary,
and the result is validated against ``ContractReport`` before it can be stored or rendered."""
from __future__ import annotations

from datetime import datetime, timezone

from agents.risk_rubric import overall_risk
from core.events import fetch_events, usage_from_events
from core.llm import get_gateway
from schemas.report import ContractReport, RunInfo, UsageSummary


def _n(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _executive_summary(r: dict) -> str:
    risks = sorted(r["risks"], key=lambda x: -x["severity_score"])
    parts = [
        f"This {r['contract_type']} ({r['quality']['page_count']} page{'' if r['quality']['page_count'] == 1 else 's'}) was reviewed with {_n(len(r['clauses']), 'evidence-backed clause')} identified across "
        f"{len({t for c in r['clauses'] for t in c['clause_types']})} CUAD categories.",
        f"Overall contract risk is {r['overall_risk_band']} ({r['overall_risk_score']}/10) under rubric v1.0; "
        f"{r['risk_distribution'].get('critical', 0)} critical, {r['risk_distribution'].get('high', 0)} high and {r['risk_distribution'].get('medium', 0)} medium-rated clauses.",
    ]
    if risks:
        top = "; ".join(f"{x['clause_type']} on page {x['evidence']['page']} ({x['severity']}, {x['severity_score']})" for x in risks[:3])
        parts.append(f"Highest-rated provisions: {top}.")
    miss = [m for m in r["missing_clauses"] if m["status"] == "missing"]
    if miss:
        parts.append(f"{_n(len(miss), 'clause')} expected for this contract type {'was' if len(miss) == 1 else 'were'} not found: " + ", ".join(m["clause_type"] for m in miss[:6]) + ("…" if len(miss) > 6 else "") + ".")
    if r["conflicts"]:
        parts.append(f"{_n(len(r['conflicts']), 'contradiction')} between clauses {'was' if len(r['conflicts']) == 1 else 'were'} detected.")
    v = r["verification"]
    parts.append("Independent verification " + ("passed." if v["passed"] else "reported unresolved errors.") +
                 (f" {_n(v['unresolved'], 'item')} {'was' if v['unresolved'] == 1 else 'were'} flagged for human review." if v["unresolved"] else ""))
    return " ".join(parts)


def assemble_report(state: dict) -> dict:
    doc = state["document"]
    gw = get_gateway()
    info = gw.info()
    wf = state["workflow_id"]
    clauses = [c for c in state.get("clauses", []) if c.get("review_status") != "rejected"]
    risks = [r for r in state.get("risks", []) if r.get("review_status") != "rejected"]
    missing = state.get("missing", [])
    scored = [r["severity_score"] for r in risks if not r.get("duplicate_of")]
    score, band, adder = overall_risk(scored, [m["clause_type"] for m in missing if m["status"] == "missing"])
    dist = {k: 0 for k in ("critical", "high", "medium", "low")}
    for r in risks:
        dist[r["severity"]] = dist.get(r["severity"], 0) + 1

    usage_raw = usage_from_events(wf)
    cost = gw.cost_usd(usage_raw["prompt_tokens"], usage_raw["completion_tokens"])
    events = fetch_events(wf, 0, 100000)
    started = events[0]["ts"] if events else datetime.now(timezone.utc).isoformat()
    now = datetime.now(timezone.utc)
    try:
        dur = (now - datetime.fromisoformat(started)).total_seconds()
    except ValueError:
        dur = None
    warnings = list(dict.fromkeys(state.get("warnings", [])))
    if info["mock"]:
        warnings.insert(0, "Generated with the offline heuristic provider (no language model). Treat results as a rule-based preview.")
    if gw.notice:
        warnings.insert(0, gw.notice)
    review = state.get("review") or {}
    meta = dict(doc["metadata"])
    parties = meta.get("parties") or []
    if not parties:
        for c in clauses:
            if "Parties" in c["clause_types"]:
                parties = [c["evidence"]["quote"][:200]]
                break
    meta["parties"] = parties
    for key, ctype in (("agreement_date", "Agreement Date"), ("governing_law", "Governing Law")):
        if not meta.get(key):
            hit = next((c for c in clauses if ctype in c["clause_types"]), None)
            if hit:
                meta[key] = hit["evidence"]["quote"][:160]

    body = {
        "document_name": state.get("filename") or "contract.pdf",
        "metadata": meta, "quality": doc["quality"], "contract_type": state.get("contract_type", "Unknown"),
        "executive_summary": "", "overall_risk_score": score, "overall_risk_band": band, "risk_distribution": dist,
        "completeness_score": state.get("completeness_score", 0.0), "consistency_score": state.get("consistency_score", 100.0),
        "clauses": clauses, "risks": risks, "missing_clauses": missing, "conflicts": state.get("conflicts", []),
        "research": state.get("research", []), "negotiation": [n for n in state.get("negotiation", []) if n.get("review_status") != "rejected"],
        "verification": state.get("verification") or {"passed": False, "issues": []},
        "run": RunInfo(workflow_id=wf, provider=info["provider"], model=info["model"], mock=info["mock"], started_at=started,
                       finished_at=now.isoformat(), duration_s=dur, status="completed_with_warnings" if warnings or not (state.get("verification") or {}).get("passed", False) else "completed",
                       usage=UsageSummary(llm_calls=usage_raw["llm_calls"], prompt_tokens=usage_raw["prompt_tokens"],
                                          completion_tokens=usage_raw["completion_tokens"], token_source=usage_raw["token_source"],
                                          estimated_cost_usd=cost), warnings=warnings).model_dump(),
        "human_review_summary": review.get("summary", {}), "extractor": state.get("extractor") or {}, "protections": state.get("protections", []),
        "recommendations": [r["recommended_action"] for r in sorted(risks, key=lambda x: -x["severity_score"])[:5]],
    }
    body["executive_summary"] = _executive_summary(body)
    body["risk_adder_for_missing_protections"] = adder
    report = ContractReport.model_validate({k: v for k, v in body.items() if k != "risk_adder_for_missing_protections"})
    out = report.model_dump()
    out["overall_risk_missing_adder"] = adder
    return {"report": out}
