"""Adapters between report shapes.

* ``to_legacy_shape``: new ContractReport -> the v1 dict the existing DOCX generator understands.
* ``legacy_to_view``: v1 stored report -> a read-only view with the same top-level keys the new UI reads.
"""
from __future__ import annotations

from datetime import timezone


def to_legacy_shape(r: dict) -> dict:
    dist = r["risk_distribution"]
    clauses = [{"clause_type": c["clause_type"], "text_excerpt": c["evidence"]["quote"], "page_number": c["evidence"]["page"],
                "section": c.get("section") or "", "confidence": c["confidence"]} for c in r["clauses"]]
    risks = [{"clause_type": x["clause_type"], "source_text": x["evidence"]["quote"], "page_number": x["evidence"]["page"],
              "risk_score": int(round(x["severity_score"])), "risk_level": x["severity"].upper() if x["severity"] != "critical" else "HIGH",
              "risk_rationale": x["reasoning"], "negotiation_tip": x["recommended_action"]} for x in r["risks"]]
    num = {c["id"]: i for i, c in enumerate(r["clauses"], start=1)}
    conflicts = [{"conflict_id": x["id"], "clause_numbers": [num.get(i, 0) for i in x["clause_ids"]], "original_clauses": [], "conflict_category": x["category"],
                  "severity": x["severity"].title(), "why_conflict": x["explanation"], "stronger_clause": "", "consequences": "", "harmonized_clause": x["suggested_resolution"]}
                 for x in r["conflicts"]]
    missing = [{"clause_type": m["clause_type"], "status": m["status"], "importance": m["importance"], "legal_risks": m["legal_risks"],
                "recommended_clause": (m["suggested_clause"] + "  [" + m["suggested_clause_label"] + "]") if m["suggested_clause"] else ""} for m in r["missing_clauses"]]
    return {
        "document_name": r["document_name"], "parties": r["metadata"].get("parties") or [], "agreement_date": r["metadata"].get("agreement_date") or "",
        "governing_law": r["metadata"].get("governing_law") or "", "analysis_timestamp": (r["run"].get("finished_at") or ""),
        "overall_risk_score": r["overall_risk_score"], "high_risk_count": dist.get("high", 0) + dist.get("critical", 0), "medium_risk_count": dist.get("medium", 0),
        "low_risk_count": dist.get("low", 0), "risk_summary": f"Overall risk {r['overall_risk_band']} ({r['overall_risk_score']}/10).",
        "executive_summary": r["executive_summary"], "risk_assessments": risks, "identified_clauses": clauses, "recommendations": r["recommendations"],
        "missing_clause_analysis": missing, "completeness_score": r["completeness_score"], "contract_type": r["contract_type"],
        "total_clauses_found": len(clauses), "consistency_score": r["consistency_score"], "consistency_explanation": "", "conflict_analysis": conflicts,
    }


def legacy_to_view(row_id: int, filename: str, upload_date, data: dict) -> dict:
    risks = data.get("risk_assessments", [])
    def band(s):
        return "critical" if s >= 8.5 else "high" if s >= 6.5 else "medium" if s >= 4 else "low"
    return {
        "legacy": True, "id": f"legacy-{row_id}", "document_name": data.get("document_name") or filename,
        "contract_type": data.get("contract_type", "Unknown"), "executive_summary": data.get("executive_summary", ""),
        "overall_risk_score": data.get("overall_risk_score", 0.0), "overall_risk_band": band(data.get("overall_risk_score", 0.0)),
        "clauses": [{"id": f"L{i}", "clause_types": [c["clause_type"]], "clause_type": c["clause_type"], "confidence": c.get("confidence", 0),
                     "evidence": {"quote": c.get("text_excerpt", ""), "page": c.get("page_number", 1), "status": "unverified"}} for i, c in enumerate(data.get("identified_clauses", []), 1)],
        "risks": [{"clause_id": "-", "clause_type": r["clause_type"], "severity_score": r.get("risk_score", 0), "severity": band(r.get("risk_score", 0)),
                   "reasoning": r.get("risk_rationale", ""), "recommended_action": r.get("negotiation_tip", ""),
                   "evidence": {"quote": r.get("source_text", ""), "page": r.get("page_number", 1), "status": "unverified"}} for r in risks],
        "missing_clauses": [{"clause_type": m["clause_type"], "status": m.get("status"), "importance": m.get("importance", ""), "legal_risks": m.get("legal_risks", ""),
                             "suggested_clause": m.get("recommended_clause", "")} for m in data.get("missing_clause_analysis", [])],
        "completeness_score": data.get("completeness_score", 0), "consistency_score": data.get("consistency_score", 100),
        "analyzed_at": upload_date.replace(tzinfo=timezone.utc).isoformat() if upload_date else None,
        "notice": "Analysed with the original v1 pipeline. Evidence was not independently verified.",
    }
