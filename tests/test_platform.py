"""Cancellation, notes, audit, limits, retrieval, tools, quality gate and the dataset API."""
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from core import cancel
from core.events import fetch_events
from core.ratelimit import RateLimiter, kind_of, limiter
from database.connection import SessionLocal
from database.models import Workflow
from tests.conftest import wait_for
from tools.registry import ToolLimitError, ToolPermissionError, ToolRegistry, ToolSpec, registry


@pytest.fixture()
def client():
    import main

    limiter.reset()
    with TestClient(main.app) as c:
        yield c


def report(wid):
    with SessionLocal() as db:
        return json.loads(db.get(Workflow, wid).report_json)


# ---- both readers
def test_two_readers_run_and_are_reconciled(run_workflow):
    wid, _ = run_workflow("services_agreement.pdf")
    done = [e["node"] for e in fetch_events(wid, limit=5000) if e["type"] == "node_completed"]
    assert done.index("classification") > max(done.index("cuad_model"), done.index("language_model"))
    r = report(wid)
    assert any(len(c["found_by"]) == 2 for c in r["clauses"]) and all(c["found_by"] for c in r["clauses"])
    assert r["extractor"]["name"] in {"cuad-linear", "cuad-roberta"}


def test_a_model_outage_still_yields_the_local_findings(run_workflow, monkeypatch):
    from core import llm

    def down(self, *a, **k):
        raise llm.TransientLLMError("simulated outage")

    monkeypatch.setattr(llm.LLMGateway, "invoke_text", down)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    wid, status = run_workflow("services_agreement.pdf")
    r = report(wid)
    assert status == "completed_with_warnings" and r["clauses"] and {tuple(c["found_by"]) for c in r["clauses"]} == {("cuad_model",)}
    assert any("language model failed" in w for w in r["run"]["warnings"])


def test_runs_without_the_cuad_model(run_workflow, monkeypatch):
    monkeypatch.setenv("CUAD_EXTRACTOR", "off")
    wid, status = run_workflow("services_agreement.pdf")
    assert status.startswith("completed") and {tuple(c["found_by"]) for c in report(wid)["clauses"]} == {("language_model",)}


# ---- quality gate
def test_quality_gate_checks_the_event_log(run_workflow):
    wid, _ = run_workflow("services_agreement.pdf")
    checks = report(wid)["quality_checks"]
    assert len(checks) == 7 and all(c["passed"] for c in checks)


def test_quality_gate_catches_a_quote_that_is_not_in_the_document(run_workflow):
    from agents.quality_agent import assure_quality

    wid, _ = run_workflow("services_agreement.pdf")
    r = report(wid)
    r["clauses"][0]["evidence"]["quote"] = "words nobody ever wrote"
    out = assure_quality({"workflow_id": wid, "report": r, "objective": {}, "document": {"pages": [{"page": 1, "text": "x"}, {"page": 2, "text": "y"}]}})
    assert "Every quote is in the document" in out["quality"]["failed"] and out["report"]["run"]["status"] == "completed_with_warnings"


def test_supervisor_reruns_a_step_that_never_ran_only_once():
    from graph.supervisor import decide

    done = {s: {} for s in ("security_scan", "classification", "risk", "missing", "conflicts", "research", "verification", "negotiation", "human_review", "report")}
    state = {"stage_done": done, "document": {"quality": {"grade": "good"}}, "clauses": [{}], "quality": {"passed": False, "missing_steps": ["conflicts"]}}
    nxt, _, upd = decide(state)
    assert nxt == "analysis" and "conflicts" in upd["stage_done"]["__reset__"]
    assert decide({**state, "retries": {"quality": 1}})[0] == "END"


# ---- cancellation
def test_cancel_stops_a_running_review_and_resume_finishes_it(client, pdfs, monkeypatch):
    from agents import conflict_agent
    from graph import nodes

    gate, reached = threading.Event(), threading.Event()
    real = conflict_agent.detect_conflicts

    def slow(state):
        reached.set()
        gate.wait(20)
        return real(state)

    import graph.build as build
    monkeypatch.setitem(nodes.NODE_FUNCS, "conflicts", slow)
    build.reset_graph()
    try:
        with pdfs["services_agreement.pdf"].open("rb") as f:
            wid = client.post("/api/workflows", files={"file": ("a.pdf", f, "application/pdf")}).json()["id"]
        assert reached.wait(30)
        assert client.post(f"/api/workflows/{wid}/cancel").json()["status"] == "cancelling"
        gate.set()
        wait_for(lambda: client.get(f"/api/workflows/{wid}").json()["status"] == "cancelled")
        nodes_done = {e["node"] for e in fetch_events(wid, limit=5000) if e["type"] == "node_completed"}
        assert "report" not in nodes_done and not cancel.requested(wid)
        assert client.post(f"/api/workflows/{wid}/cancel").status_code == 409
        client.post(f"/api/workflows/{wid}/retry?mode=resume")
        wait_for(lambda: client.get(f"/api/workflows/{wid}").json()["status"].startswith("completed"))
        ran = [e["node"] for e in fetch_events(wid, limit=5000) if e["type"] == "node_started"]
        assert ran.count("document_intelligence") == 1, "resuming must not repeat finished work"
    finally:
        gate.set()
        build.reset_graph()


# ---- notes, audit, limits
def test_notes_and_audit_trail(client, run_workflow):
    wid, _ = run_workflow("minimal_consulting.pdf")
    n = client.post(f"/api/workflows/{wid}/notes", json={"body": "Ask finance", "clause_id": "c-001", "page": 1})
    assert n.status_code == 201 and client.get(f"/api/workflows/{wid}/notes").json()[0]["body"] == "Ask finance"
    assert client.post(f"/api/workflows/{wid}/notes", json={"body": "   "}).status_code == 422
    assert client.delete(f"/api/workflows/{wid}/notes/{n.json()['id']}").status_code == 200
    trail = client.get(f"/api/audit?target={wid}").json()
    assert [e["action"] for e in trail] == ["note_deleted", "note_added"] and "Ask finance" not in json.dumps(trail), "notes stay out of the audit log"


def test_rate_limiter_refills_over_time():
    r = RateLimiter()
    assert [r.take("a", "uploads", 2, now=0) > 0 for _ in range(3)] == [False, False, True]
    assert r.take("b", "uploads", 2, now=0) == 0 and r.take("a", "uploads", 2, now=31) == 0 and r.take("a", "x", 0, now=0) == 0
    assert (kind_of("POST", "/api/workflows"), kind_of("GET", "/api/x"), kind_of("DELETE", "/api/x")) == ("uploads", "reads", "writes")


def test_too_many_uploads_get_a_429(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_UPLOADS_PER_MIN", "2")
    from core.settings import reload_settings

    reload_settings()
    try:
        codes = [client.post("/api/workflows", files={"file": ("a.txt", b"x", "text/plain")}).status_code for _ in range(3)]
    finally:
        monkeypatch.undo()
        reload_settings()
        limiter.reset()
    assert codes == [400, 400, 429]


def test_langsmith_needs_two_switches(monkeypatch):
    from core.tracing import configure_tracing, tracing_destination

    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("ALLOW_LANGSMITH", "false")
    assert configure_tracing() is False and tracing_destination() is None
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("ALLOW_LANGSMITH", "true")
    assert configure_tracing() is True and tracing_destination() == "api.smith.langchain.com"


# ---- retrieval
def test_hybrid_search_finds_the_same_kind_of_clause_and_filters():
    from rag.store import get_kb

    col = get_kb().get("cuad_library")
    q = "This contract is governed by the laws of the State of Texas, excluding its conflict of laws rules."
    hits = col.search(q, 5)
    assert sum(c.metadata["clause_type"] == "Governing Law" for c, _ in hits) >= 4 and all(0 <= s <= 1 for _, s in hits)
    assert {c.metadata["clause_type"] for c, _ in col.search(q, 5, metadata_filter={"clause_type": "Insurance"})} == {"Insurance"}
    assert col.search("", 5) == [] and col.as_retriever(3).invoke(q)[0].metadata["chunk_id"].startswith("cuad-")


def test_bm25_prefers_the_rarer_word():
    from rag.search import BM25

    s = BM25(["payment due monthly", "payment escrow agent", "payment terms apply"]).scores("payment escrow")
    assert s.argmax() == 1


def test_jurisdictions_stay_separate(tmp_path):
    from dataclasses import replace

    from core.settings import get_settings
    from rag.store import KnowledgeBase

    for code, word in (("ohio", "buckeye"), ("texas", "lonestar")):
        d = tmp_path / "jurisdictions" / code
        d.mkdir(parents=True)
        (d / "law.txt").write_text(f"The {word} statute covers assignment of contracts.")
        (d / "sources.json").write_text(json.dumps({"law.txt": {"title": f"{code} act", "verified": True, "jurisdiction": code}}))
    kb = KnowledgeBase(replace(get_settings(), knowledge_dir=tmp_path))
    hits = kb.get("jurisdiction:ohio").search("assignment of contracts statute", 5)
    assert hits and all(c.metadata["jurisdiction"] == "ohio" for c, _ in hits) and kb.get("jurisdiction:utah") is None


# ---- tools
def test_twelve_or_more_tools_with_schemas(client):
    tools = {t["name"]: t for t in client.get("/api/tools").json()}
    assert {"parse_pdf", "ocr_page", "extract_cuad_clauses", "search_contract", "compare_contracts", "verify_quote", "lookup_legal_source", "score_clause_risk",
            "render_report", "validate_citations", "document_metadata", "workflow_status"} <= set(tools)
    assert all(t["input_schema"] and t["output_schema"] and t["description"] for t in tools.values())


def test_agents_only_see_and_use_tools_they_are_allowed():
    names = {t["name"] for t in registry.available_to({"read_knowledge"})}
    assert "search_knowledge" in names and "parse_pdf" not in names
    with pytest.raises(ToolPermissionError):
        registry.call("parse_pdf", {"path": "x"}, {"read_knowledge"})
    lc = {t.name: t for t in registry.as_langchain_tools({"read_knowledge"}, ["validate_citations"])}
    assert lc["validate_citations"].invoke({"chunk_ids": ["made-up"]})["unknown"] == ["made-up"]


def test_call_budget_is_enforced():
    from pydantic import BaseModel

    class Io(BaseModel):
        x: int = 0

    r = ToolRegistry()
    r.register(ToolSpec("t", "", Io, Io, lambda a: {"x": 1}, max_calls_per_run=2))
    r.call("t", {}, set()), r.call("t", {}, set())
    with pytest.raises(ToolLimitError):
        r.call("t", {}, set())


def test_tool_choices_outside_the_menu_are_ignored(monkeypatch):
    from agents import research_agent as ra
    from core.llm import LLMGateway

    monkeypatch.setattr(LLMGateway, "invoke_text", lambda self, t, s, u: (json.dumps([{"clause_id": "c-001", "tool": "delete_everything"}, {"clause_id": "c-999", "tool": "search_knowledge"}]), {}))
    plan, how = ra.choose_tools([{"clause_id": "c-001", "clause_type": "Insurance", "severity": "high", "evidence": {"quote": "q"}}], False)
    assert [c.tool for c in plan] == ["search_knowledge"] and "default" in how


def test_invented_citations_are_removed(run_workflow):
    from agents.verification_agent import check_evidence, verify

    wid, _ = run_workflow("services_agreement.pdf")
    from graph.build import get_graph

    s = dict(get_graph().get_state({"configurable": {"thread_id": wid}}).values)
    s["research"][0]["citations"][0]["chunk_id"] = "smith-v-jones-1998"
    s.update(check_evidence(s))
    out = verify(s)
    assert all(c["chunk_id"] != "smith-v-jones-1998" for n in out["research"] for c in n["citations"])


# ---- protections and likelihood
def test_protections_outside_cuad_are_found_by_wording(run_workflow):
    wid, _ = run_workflow("services_agreement.pdf")
    p = {x["name"]: x for x in report(wid)["protections"]}
    assert p["Indemnification"]["found"] and p["Indemnification"]["page"] and not p["Force majeure"]["found"] and "Check" in p["Force majeure"]["note"]


@pytest.mark.parametrize("text,level", [("This Agreement shall automatically renew.", "likely"), ("Provider may terminate for convenience.", "possible"),
                                        ("In the event of a material breach by Client, sums fall due.", "remote"), ("The colour is blue.", None)])
def test_likelihood_reads_only_the_wording(text, level):
    from agents.risk_rubric import likelihood

    assert likelihood(text)[0] == level


# ---- dataset and operations API
def test_dataset_and_evaluation_api(client):
    d = client.get("/api/dataset").json()
    assert d["statistics"]["contracts"] == 510 and len(d["categories"]) == 41 and d["provenance"]["license"] == "CC BY 4.0"
    ex = client.get("/api/dataset/categories/Rofr/Rofo/Rofn").json()
    assert ex["examples"] and client.get("/api/dataset/categories/Nope").status_code == 404
    ev = client.get("/api/evaluation").json()
    assert ev["runs"] and all(len(r["per_category"]) == 41 for r in ev["runs"]) and "errors" not in ev["runs"][0]
    assert client.get("/api/evaluation/../../etc/validation/errors?category=x").status_code == 404


def test_uploaded_contracts_never_reach_the_benchmark(client, run_workflow):
    from cuad import paths

    before = sorted((p.name, p.stat().st_size) for p in paths.DATA.rglob("*") if p.is_file())
    run_workflow("services_agreement.pdf")
    assert sorted((p.name, p.stat().st_size) for p in paths.DATA.rglob("*") if p.is_file()) == before
    assert "Northwind" not in json.dumps(client.get("/api/dataset").json())


def test_operations_are_computed_from_events(client, run_workflow):
    wid, _ = run_workflow("services_agreement.pdf")
    o = client.get("/api/observability").json()
    assert o["reviews"]["total"] >= 1 and {"cuad_model", "language_model", "quality_assurance"} <= {s["node"] for s in o["steps"]}
    assert o["quality"]["passages_proposed_by_language_model"] > 0 and o["model"]["token_source"] == "estimated"


def test_many_reviews_at_once_stay_apart(client, pdfs):
    names = ["services_agreement.pdf", "conflicting_terms.pdf", "minimal_consulting.pdf"]
    out = client.post("/api/batches", files=[("files", (n, pdfs[n].read_bytes(), "application/pdf")) for n in names] + [("files", ("bad.pdf", b"nope", "application/pdf"))]).json()
    assert len(out["accepted"]) == 3 and out["rejected"][0]["filename"] == "bad.pdf"
    for a in out["accepted"]:
        wait_for(lambda a=a: client.get(f"/api/workflows/{a['id']}").json()["status"].startswith("completed"), timeout=60)
        assert report(a["id"])["document_name"] == a["filename"]
    assert client.post(f"/api/batches/{out['batch_id']}/retry").json()["retried"] == []


def test_mcp_tools_are_read_only(run_workflow):
    import mcp_server

    wid, _ = run_workflow("services_agreement.pdf")
    assert mcp_server.GRANTS == {"read_reports", "read_knowledge"}
    assert mcp_server.search_contract(wid, "liability")["hits"] and "error" in mcp_server.review_status("../../etc/passwd")
    assert mcp_server.rate_clause("Uncapped Liability", "Liability is unlimited.")["score"] > 6
