
import pytest
from fastapi.testclient import TestClient

import main
from tests.conftest import wait_for


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def _upload(client, pdfs, name="services_agreement.pdf", **kw):
    r = client.post("/api/workflows", files={"file": (name, pdfs[name].read_bytes(), "application/pdf")}, **kw)
    assert r.status_code == 202, r.text
    return r.json()["id"]


def _done(client, wid):
    return wait_for(lambda: (s := client.get(f"/api/workflows/{wid}").json())["status"] not in {"queued", "running"} and s, timeout=60)


def test_health_discloses_mock(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["mock"] is True


def test_upload_run_and_artifacts(client, pdfs):
    wid = _upload(client, pdfs)
    s = _done(client, wid)
    assert s["status"] in {"completed", "completed_with_warnings"}
    rep = client.get(f"/api/workflows/{wid}/report").json()
    assert rep["document_name"] == "services_agreement.pdf" and rep["disclaimer"]
    pdf = client.get(f"/api/workflows/{wid}/report.pdf")
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF-")
    dx = client.get(f"/api/workflows/{wid}/report.docx")
    assert dx.status_code == 200 and dx.content[:2] == b"PK"
    assert client.get(f"/api/workflows/{wid}/pdf").content.startswith(b"%PDF-")
    ev = client.get(f"/api/workflows/{wid}/events").json()
    assert ev["events"] and client.get(f"/api/workflows/{wid}/events?after={ev['events'][-1]['id']}").json()["events"] == []
    g = client.get(f"/api/workflows/{wid}/graph").json()
    assert {"nodes", "edges", "node_state", "mermaid"} <= set(g) and g["node_state"]["classification"]["status"] == "completed"


@pytest.mark.parametrize("bad", [("x.txt", b"hello"), ("x.pdf", b"not a pdf"), ("x.pdf", b""), ("../../x.pdf", b"MZ....")])
def test_bad_uploads_rejected(client, bad):
    r = client.post("/api/workflows", files={"file": (bad[0], bad[1], "application/pdf")})
    assert r.status_code in {400, 413}


def test_unknown_workflow_404(client):
    assert client.get("/api/workflows/does-not-exist").status_code == 404
    assert client.get("/api/workflows/does-not-exist/report").status_code == 404


def test_report_before_completion_is_409(client, pdfs, monkeypatch):

    monkeypatch.setattr(main.services, "submit", lambda *a, **k: None)  # never executes
    wid = _upload(client, pdfs)
    assert client.get(f"/api/workflows/{wid}/report").status_code == 409
    assert client.get(f"/api/workflows/{wid}/review").status_code == 409


def test_review_flow_over_http(client, pdfs):
    client.put("/api/settings", json={"human_review": "always"})
    try:
        wid = _upload(client, pdfs)
        wait_for(lambda: client.get(f"/api/workflows/{wid}").json()["status"] == "awaiting_review", timeout=60)
        pend = client.get(f"/api/workflows/{wid}/review").json()
        assert pend["clauses"] and pend["request"]["reasons"]
        assert client.post(f"/api/workflows/{wid}/retry").status_code == 409
        r = client.post(f"/api/workflows/{wid}/review", json={"reviewer": "t", "approve_all_remaining": True})
        assert r.status_code == 202
        assert _done(client, wid)["status"] in {"completed", "completed_with_warnings"}
        assert client.post(f"/api/workflows/{wid}/review", json={"approve_all_remaining": True}).status_code == 409
    finally:
        client.put("/api/settings", json={"human_review": "never"})


def test_settings_validation_and_no_secrets(client):
    assert client.put("/api/settings", json={"human_review": "bogus"}).status_code == 422
    body = client.get("/api/settings").json()
    flat = str(body).lower()
    assert "api_key_configured" in flat and "sk-" not in flat and "gsk_" not in flat


def test_compare_two_versions(client, pdfs):
    a, b = _upload(client, pdfs), _upload(client, pdfs, "conflicting_terms.pdf")
    _done(client, a), _done(client, b)
    c = client.get(f"/api/compare?a={a}&b={b}").json()
    assert {"added_clauses", "removed_clauses", "modified_clauses", "increased_risk", "reduced_risk", "overall_risk_delta"} <= set(c)
    same = client.get(f"/api/compare?a={a}&b={a}").json()
    assert same["added_clauses"] == same["removed_clauses"] == same["modified_clauses"] == [] and same["overall_risk_delta"] == 0


def test_batch_with_one_bad_file(client, pdfs):
    files = [("files", ("a.pdf", pdfs["services_agreement.pdf"].read_bytes(), "application/pdf")), ("files", ("bad.pdf", b"nope", "application/pdf"))]
    r = client.post("/api/batches", files=files, data={"name": "t"}).json()
    assert len(r["accepted"]) == 1 and len(r["rejected"]) == 1
    wait_for(lambda: all(w["status"] not in {"queued", "running"} for b in client.get("/api/batches").json() if b["id"] == r["batch_id"] for w in b["workflows"]), timeout=60)


def test_feedback_export(client):
    assert client.get("/api/feedback").json()["count"] >= 0
    assert client.get("/api/feedback?format=jsonl").status_code == 200


def test_delete_removes_file_and_rows(client, pdfs):
    from pathlib import Path

    from database.connection import SessionLocal
    from database.models import Workflow

    wid = _upload(client, pdfs)
    _done(client, wid)
    with SessionLocal() as db:
        path = Path(db.get(Workflow, wid).stored_path)
    assert path.exists()
    assert client.delete(f"/api/workflows/{wid}").status_code == 200
    assert not path.exists() and client.get(f"/api/workflows/{wid}").status_code == 404


def test_tools_listed_with_permissions(client):
    names = {t["name"] for t in client.get("/api/tools").json()}
    assert {"parse_pdf", "verify_quote", "score_clause_risk", "search_knowledge"} <= names


def test_security_headers(client):
    h = client.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff" and "default-src" in h["content-security-policy"]


def test_auth_isolation(monkeypatch, pdfs):
    from core.settings import Settings

    s = Settings(api_keys_raw="alice:ka,bob:kb")
    monkeypatch.setattr("core.security.get_settings", lambda: s)
    with TestClient(main.app) as c:
        assert c.get("/api/workflows").status_code == 401
        ha, hb = {"X-API-Key": "ka"}, {"X-API-Key": "kb"}
        r = c.post("/api/workflows", files={"file": ("a.pdf", pdfs["services_agreement.pdf"].read_bytes(), "application/pdf")}, headers=ha)
        wid = r.json()["id"]
        assert c.get(f"/api/workflows/{wid}", headers=ha).status_code == 200
        assert c.get(f"/api/workflows/{wid}", headers=hb).status_code == 404, "another user's workflow must be invisible"
        assert c.delete(f"/api/workflows/{wid}", headers=hb).status_code == 404
        assert all(w["id"] != wid for w in c.get("/api/workflows", headers=hb).json())
        wait_for(lambda: c.get(f"/api/workflows/{wid}", headers=ha).json()["status"] not in {"queued", "running"}, timeout=60)


def test_page_render_and_locate_evidence(client, pdfs):
    wid = _upload(client, pdfs)
    _done(client, wid)
    png = client.get(f"/api/workflows/{wid}/page/1.png?scale=1")
    assert png.status_code == 200 and png.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert client.get(f"/api/workflows/{wid}/page/999.png").status_code == 404
    rep = client.get(f"/api/workflows/{wid}/report").json()
    ev = client.get(f"/api/workflows/{wid}/evidence").json()
    assert len(ev["pages"]) == 2
    for c in rep["clauses"]:
        loc = ev["items"][c["id"]]
        assert loc["matched"] == 1.0 and loc["boxes"], c["evidence"]["quote"]
        assert all(0 <= b["x"] <= 1 and 0 <= b["y"] <= 1 for b in loc["boxes"])


def test_locate_covers_whole_quote_and_never_guesses(pdfs):
    from api.pages import locate_many
    q = "During the term and for a period of five (5) years thereafter, the Client shall not, directly or indirectly, engage in any business that competes with the Provider anywhere in the world."
    r = locate_many(pdfs["services_agreement.pdf"], {"a": (2, q), "b": (1, "a passage that is nowhere in this contract at all")})
    assert len(r["items"]["a"]["boxes"]) == 2  # wraps onto a second line, which must be covered too
    assert r["items"]["b"]["boxes"] == []


def test_agent_stats_from_recorded_events(client, pdfs):
    wid = _upload(client, pdfs)
    _done(client, wid)
    stats = client.get("/api/agent-stats").json()
    assert any(s["node"] == "risk" and s["runs"] >= 1 for s in stats)


def test_portfolio_lists_real_finding_scores(client, pdfs):
    wid = _upload(client, pdfs)
    _done(client, wid)
    row = next(r for r in client.get("/api/portfolio").json() if r["id"] == wid)
    rep = client.get(f"/api/workflows/{wid}/report").json()
    assert sorted(f["score"] for f in row["findings"]) == sorted(r["severity_score"] for r in rep["risks"])
