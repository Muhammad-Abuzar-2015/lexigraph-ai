import pytest

from api.compare import compare_reports
from reports.pdf_report import render_pdf
from reports.shapes import legacy_to_view, to_legacy_shape
from tools.registry import ToolError, ToolPermissionError, registry


def _mk(name, clauses, risks):
    return {"document_name": name, "overall_risk_score": 5.0, "overall_risk_band": "medium", "clauses": clauses, "risks": risks}


def _c(i, t, q, page=1):
    return {"id": i, "clause_types": [t], "evidence": {"quote": q, "page": page}}


def test_compare_detects_added_removed_modified_and_financial():
    a = _mk("a", [_c("c-1", "Cap On Liability", "Liability shall not exceed $100,000."), _c("c-2", "Governing Law", "Governed by the laws of Delaware.")],
            [{"clause_type": "Cap On Liability", "severity_score": 3.0}])
    b = _mk("b", [_c("c-1", "Cap On Liability", "Liability shall not exceed $500,000."), _c("c-3", "Audit Rights", "Customer may audit records annually.")],
            [{"clause_type": "Cap On Liability", "severity_score": 5.0}])
    r = compare_reports(a, b)
    assert [x["clause_type"] for x in r["added_clauses"]] == ["Audit Rights"]
    assert [x["clause_type"] for x in r["removed_clauses"]] == ["Governing Law"]
    assert r["modified_clauses"][0]["clause_type"] == "Cap On Liability"
    assert r["changed_financial_terms"] and "$500,000" in str(r["changed_financial_terms"])
    assert r["increased_risk"][0]["delta"] == 2.0


def test_tool_permissions_and_validation():
    with pytest.raises(ToolPermissionError):
        registry.call("verify_quote", {"page_text": "x" * 20, "quote": "x" * 12}, granted=frozenset())
    with pytest.raises(ToolError):
        registry.get("no_such_tool")
    spec = registry.get("verify_quote")
    out = registry.call("verify_quote", {"page_text": "Payment is due within thirty days.", "quote": "due within thirty days"}, granted=spec.permissions)
    assert out["status"] == "exact"
    with pytest.raises(ToolError):
        registry.call("verify_quote", {"page_text": 5}, granted=spec.permissions)


def test_jurisdiction_lookup_reports_unavailable_instead_of_guessing():
    spec = registry.get("lookup_legal_source")
    out = registry.call("lookup_legal_source", {"query": "limitation of liability", "jurisdiction": "XX"}, granted=spec.permissions)
    assert out["available"] is False and out["hits"] == []


def test_pdf_render_and_docx_adapter_from_real_report(run_workflow):
    import json

    from database.connection import SessionLocal
    from database.models import Workflow

    wid, _ = run_workflow("services_agreement.pdf")
    with SessionLocal() as db:
        rep = json.loads(db.get(Workflow, wid).report_json)
    pdf = render_pdf(rep)
    assert pdf.startswith(b"%PDF-") and len(pdf) > 3000
    legacy = to_legacy_shape(rep)
    assert legacy["risk_assessments"] and legacy["overall_risk_score"] == rep["overall_risk_score"]
    from reports.docx_generator import generate_docx_report
    import tempfile
    import pathlib

    out = pathlib.Path(tempfile.mkdtemp()) / "r.docx"
    generate_docx_report(legacy, out)
    assert out.stat().st_size > 5000


def test_legacy_report_adapter_handles_v1_zero_clause_reports():
    from datetime import datetime

    view = legacy_to_view(1, "old.pdf", datetime(2025, 1, 1), {"overall_risk_score": 0.0, "identified_clauses": [], "risk_assessments": []})
    assert view["legacy"] and view["notice"] and view["clauses"] == []
