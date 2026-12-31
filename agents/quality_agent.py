"""Quality Assurance agent: the last gate before a report is released.

It trusts the event log, not the agents' own claims: did the required steps really run, does everything in the report still
resolve to a passage in the document, did a person approve what needed approval, and can the file actually be produced?
"""
from __future__ import annotations

from pydantic import ValidationError

from agents.grounding import collapse
from core.events import emit, fetch_events
from schemas.report import ContractReport, QualityCheck
from tools.registry import registry

REQUIRED = ["document_intelligence", "security_scan", "classification", "risk_scoring", "risk", "missing", "conflicts", "evidence_check", "verification", "report"]
GRANTS = {"render_report", "read_document"}


def assure_quality(state: dict) -> dict:
    rep, checks = state["report"], []

    def check(name: str, passed: bool, detail: str) -> None:
        checks.append(QualityCheck(name=name, passed=bool(passed), detail=detail).model_dump())

    done = {e["node"] for e in fetch_events(state["workflow_id"], 0, 100000) if e["type"] == "node_completed"}
    need = [*REQUIRED, *(["retrieval", "research"] if state["objective"].get("enable_research", True) else []),
            *(["negotiation"] if state["objective"].get("enable_negotiation", True) else [])]
    absent = [n for n in need if n not in done]
    check("Every required step ran", not absent, "All steps are in the event log" if not absent else "Not in the event log: " + ", ".join(absent))

    try:
        ContractReport.model_validate({k: v for k, v in rep.items() if k in ContractReport.model_fields})
        check("The report matches its schema", True, "All fields validated")
    except ValidationError as exc:
        check("The report matches its schema", False, str(exc.errors()[0]["msg"]))

    pages = {p["page"]: collapse(p["text"]) for p in state["document"]["pages"]}
    lost = [c["id"] for c in rep["clauses"] if c["evidence"]["status"] == "exact" and collapse(c["evidence"]["quote"]) not in pages.get(c["evidence"]["page"], "")]
    check("Every quote is in the document", not lost, f"{len(rep['clauses'])} quotes re-read" if not lost else "Not found: " + ", ".join(lost[:5]))

    ids = {c["id"] for c in rep["clauses"]}
    loose = [x["clause_id"] for x in [*rep["risks"], *rep["negotiation"], *rep["research"]] if x["clause_id"] not in ids]
    check("Every finding points to a clause", not loose, "No loose references" if not loose else "Loose: " + ", ".join(sorted(set(loose))[:5]))

    check("Findings were independently verified", rep["verification"]["passed"], "Verification passed" if rep["verification"]["passed"] else "Verification left open errors")

    asked = bool(state.get("review_reasons"))
    answered = bool(state.get("review"))
    check("Required approvals are in place", answered or not asked, "A reviewer decided" if answered else "No approval was required" if not asked else "Review was required but no decision is recorded")

    try:
        size = registry.call("render_report", {"report": rep, "format": "pdf"}, GRANTS)["bytes"]
        check("The PDF can be produced", size > 1000, f"{size // 1024} KB")
    except Exception as exc:  # noqa: BLE001  (any renderer failure is a failed check, not a crash)
        check("The PDF can be produced", False, type(exc).__name__)

    failed = [c["name"] for c in checks if not c["passed"]]
    emit("note" if not failed else "warning", node="quality_assurance", message=f"{len(checks) - len(failed)} of {len(checks)} checks passed" + (f"; failed: {'; '.join(failed)}" if failed else ""),
         passed=len(checks) - len(failed), failed=len(failed))
    rep = {**rep, "quality_checks": checks}
    if failed:
        rep["run"] = {**rep["run"], "status": "completed_with_warnings", "warnings": [*rep["run"]["warnings"], *(f"Quality check failed: {n}." for n in failed)]}
    return {"report": rep, "quality": {"passed": not failed, "failed": failed, "missing_steps": absent}}
