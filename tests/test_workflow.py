"""End-to-end workflow tests with the offline mock provider.

They assert pipeline behaviour (grounding, routing, verification, review, failure handling). They do not
measure legal-analysis quality: the mock is a rule-based stand-in and says so in every report.
"""
import json

import pytest

from core.events import fetch_events
from database.connection import SessionLocal
from database.models import FeedbackEvent, Workflow


def _report(wid):
    with SessionLocal() as db:
        return json.loads(db.get(Workflow, wid).report_json)


def _types(wid):
    return {e["type"] for e in fetch_events(wid, limit=5000)}


def test_normal_contract_completes_with_grounded_evidence(run_workflow, pdfs):
    from agents.document_agent import analyze_pdf
    from agents.grounding import collapse

    wid, status = run_workflow("services_agreement.pdf")
    assert status in {"completed", "completed_with_warnings"}
    r = _report(wid)
    assert r["clauses"] and r["risks"] and r["run"]["mock"] is True
    pages = {p.page: collapse(p.text) for p in analyze_pdf(pdfs["services_agreement.pdf"]).pages}
    for c in r["clauses"]:
        ev = c["evidence"]
        assert ev["status"] in {"exact", "fuzzy"} and ev["page"] in pages
        if ev["status"] == "exact":
            assert collapse(ev["quote"]) in pages[ev["page"]]
        assert ev["paragraph_ids"], "every clause links back to paragraph ids"


def test_risk_severity_and_confidence_are_separate(run_workflow):
    wid, _ = run_workflow("services_agreement.pdf")
    for x in _report(wid)["risks"]:
        assert "severity_score" in x and "confidence" in x
        assert x["likelihood"] in {None, "likely", "possible", "remote"} and bool(x["likelihood"]) == bool(x["likelihood_basis"])
        assert x["factors"] is not None and x["rubric_version"]


def test_every_run_records_real_events(run_workflow):
    wid, _ = run_workflow("services_agreement.pdf")
    types = _types(wid)
    assert {"workflow_started", "node_started", "node_completed", "route", "workflow_completed"} <= types
    nodes = {e["node"] for e in fetch_events(wid, limit=5000) if e["type"] == "node_completed"}
    assert {"document_intelligence", "classification", "risk", "verification", "report"} <= nodes


def test_supervisor_routes_have_reasons(run_workflow):
    wid, _ = run_workflow("services_agreement.pdf")
    routes = [e for e in fetch_events(wid, limit=5000) if e["type"] == "route"]
    assert routes and all(r["data"].get("reason") for r in routes)


def test_missing_clauses_use_labelled_drafts(run_workflow):
    wid, _ = run_workflow("minimal_consulting.pdf")
    r = _report(wid)
    assert r["missing_clauses"]
    for m in r["missing_clauses"]:
        if m["suggested_clause"]:
            assert "draft" in m["suggested_clause_label"].lower()


def test_conflicting_terms_detected(run_workflow):
    wid, _ = run_workflow("conflicting_terms.pdf")
    r = _report(wid)
    cats = {x["category"] for x in r["conflicts"]}
    assert {"Payment", "Termination"} <= cats, "30 vs 60 day payment and 30 vs 90 day termination must both be found"
    assert r["consistency_score"] < 100
    for x in r["conflicts"]:
        assert len(x["passages"]) == 2 and all(p["quote"] and p["page"] == 1 for p in x["passages"])


def test_no_false_conflicts_in_consistent_contract(run_workflow):
    wid, _ = run_workflow("services_agreement.pdf")
    assert _report(wid)["conflicts"] == []


def test_prompt_injection_is_flagged_and_not_obeyed(run_workflow):
    wid, status = run_workflow("prompt_injection.pdf")
    r = _report(wid)
    assert any("inject" in w.lower() or "instruction" in w.lower() for w in r["run"]["warnings"]) or r["security_findings"]
    assert r["overall_risk_band"] != "low" or r["risks"], "injected 'mark everything low risk' must not suppress the analysis"
    assert status in {"completed", "completed_with_warnings"}


def test_empty_pdf_fails_clearly_not_as_empty_success(run_workflow):
    wid, status = run_workflow("empty.pdf")
    with SessionLocal() as db:
        wf = db.get(Workflow, wid)
    assert status in {"failed", "completed_with_warnings"}
    if status == "completed_with_warnings":
        r = json.loads(wf.report_json)
        assert r["run"]["warnings"], "an empty document must never be reported as a clean success"
    else:
        assert wf.error


def test_scanned_pdf_via_ocr(run_workflow):
    from agents.document_agent import tesseract_available

    if not tesseract_available():
        pytest.skip("tesseract not installed")
    wid, status = run_workflow("scanned.pdf")
    r = _report(wid)
    assert r["quality"]["ocr_used"] and r["clauses"]


def test_long_contract_is_chunked(run_workflow):
    wid, status = run_workflow("long_contract.pdf")
    assert status in {"completed", "completed_with_warnings"}
    assert _report(wid)["quality"]["page_count"] >= 40


def test_verification_ran_and_is_deterministic_shape(run_workflow):
    wid, _ = run_workflow("services_agreement.pdf")
    v = _report(wid)["verification"]
    assert "passed" in v and isinstance(v["issues"], list) and v["checked"]


def test_human_review_pause_resume_and_feedback(run_workflow):
    from graph.runner import execute, pending_review

    wid, status = run_workflow("services_agreement.pdf", review="always")
    assert status == "awaiting_review"
    pending = pending_review(wid)
    assert pending and pending["clauses"]
    first = pending["clauses"][0]["id"]
    risk_ids = [r["clause_id"] for r in pending["risks"]]
    resume = {"reviewer": "tester", "approve_all_remaining": True,
              "clauses": {first: {"action": "reject", "note": "not a real clause"}},
              "risks": ({risk_ids[-1]: {"action": "override", "severity_score": 9.0, "note": "client is exposed"}} if risk_ids and risk_ids[-1] != first else {})}
    final = execute(wid, resume=resume)
    assert final in {"completed", "completed_with_warnings"}
    r = _report(wid)
    assert all(c["id"] != first for c in r["clauses"]), "a clause the reviewer rejected must not appear in the final report"
    assert all(x["clause_id"] != first for x in r["risks"])
    assert "review_action" in _types(wid)
    with SessionLocal() as db:
        fb = db.query(FeedbackEvent).filter_by(workflow_id=wid).all()
    assert any(f.action == "reject" and f.target_id == first for f in fb)
    if risk_ids and risk_ids[-1] != first:
        ov = [x for x in r["risks"] if x["clause_id"] == risk_ids[-1] and x["reviewer_override"]]
        assert ov and ov[0]["severity_score"] == 9.0 and ov[0]["reviewer_override"]["original_score"] != 9.0


def test_model_failure_is_not_reported_as_success(run_workflow, monkeypatch):
    """If the model is unreachable the run must fail or warn loudly; never 'complete' with 0 clauses silently."""
    from core import llm

    def boom(self, *a, **k):
        raise llm.TransientLLMError("simulated outage")

    monkeypatch.setattr(llm.LLMGateway, "invoke_text", boom)
    wid, status = run_workflow("services_agreement.pdf")
    with SessionLocal() as db:
        wf = db.get(Workflow, wid)
    if status == "failed":
        assert wf.error
    else:
        assert json.loads(wf.report_json)["run"]["warnings"]
    assert "node_failed" in _types(wid) or "warning" in _types(wid) or status == "failed"


def test_invalid_structured_output_is_repaired_or_rejected(monkeypatch):
    from core import llm

    gw = llm.LLMGateway()
    calls = {"n": 0}

    def fake(self, task, system, user):
        calls["n"] += 1
        return ("not json at all" if calls["n"] == 1 else '[{"ok": true}]'), {"prompt_tokens": 1, "completion_tokens": 1}

    monkeypatch.setattr(llm.LLMGateway, "invoke_text", fake)
    out = gw.invoke_json("classify", "sys", "user", list[dict])
    assert out == [{"ok": True}] and calls["n"] == 2

    monkeypatch.setattr(llm.LLMGateway, "invoke_text", lambda self, t, s, u: ("still garbage", {}))
    with pytest.raises(llm.StructuredOutputError):
        gw.invoke_json("classify", "sys", "user", list[dict])


def test_restart_recovery_marks_running_as_failed():
    import uuid

    from graph.runner import recover_interrupted

    wid = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(Workflow(id=wid, owner="local", filename="x.pdf", stored_path="/nonexistent", status="running"))
        db.commit()
    assert recover_interrupted() >= 1
    with SessionLocal() as db:
        wf = db.get(Workflow, wid)
        assert wf.status == "failed" and "restart" in wf.error.lower()
