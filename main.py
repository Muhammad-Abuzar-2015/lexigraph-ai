"""LexiGraph AI API (FastAPI). Run: ``python main.py`` or ``uvicorn main:app``."""
from __future__ import annotations

import json
import mimetypes
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent))

from api.compare import compare_reports  # noqa: E402
from api.deps import get_principal  # noqa: E402
from api import dataset as dataset_api  # noqa: E402
from api import observability  # noqa: E402
from api import pages as pagetools  # noqa: E402
from api import services  # noqa: E402
from core import audit  # noqa: E402
from core.events import fetch_events  # noqa: E402
from core.llm import get_gateway  # noqa: E402
from core.logging import configure_logging, get_logger  # noqa: E402
from core.ratelimit import kind_of, limiter  # noqa: E402
from core.security import Principal, UploadRejected, resolve_principal, validate_pdf_upload  # noqa: E402
from core.settings import get_settings  # noqa: E402
from core.tracing import configure_tracing, tracing_destination  # noqa: E402
from cuad.extractor import get_extractor  # noqa: E402
from database.connection import SessionLocal, init_db  # noqa: E402
from database.models import AnalyzedContract, Batch, ClauseExample, ClauseType, FeedbackEvent, ReviewNote, Workflow  # noqa: E402
from graph.build import get_graph  # noqa: E402
from graph.review import ReviewDecision  # noqa: E402
from graph.runner import cancel_workflow, pending_review, recover_interrupted, submit  # noqa: E402
from reports.docx_generator import generate_docx_report  # noqa: E402
from reports.pdf_report import render_pdf  # noqa: E402
from reports.shapes import legacy_to_view, to_legacy_shape  # noqa: E402
import tools.builtin  # noqa: E402,F401  (registers tools)
from tools.registry import registry  # noqa: E402

BASE = Path(__file__).resolve().parent
FRONTEND = BASE / "frontend" / "dist"  # built by `npm run build` in frontend/
log = get_logger("legallens.api")
ACTIVE = {"queued", "running"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    configure_logging(s.log_level)
    s.ensure_dirs()
    if configure_tracing():
        log.warning("LangSmith tracing is ON: prompts, including contract text, are sent to %s", tracing_destination())
    init_db()
    n = recover_interrupted()
    purged = services.purge_expired()
    get_graph()  # compile once, fail fast
    info = get_gateway().info()
    log.info("LexiGraph AI ready (provider=%s mock=%s, recovered=%d, purged=%d, auth=%s)", info["provider"], info["mock"], n, purged, s.auth_enabled)
    yield


app = FastAPI(title="LexiGraph AI - Multi-Agent Legal Contract Review", version="3.0.0", lifespan=lifespan,
              description="Supervisor-orchestrated LangGraph workflow with evidence-grounded clause analysis. Outputs are AI-generated drafts, not legal advice.")
app.add_middleware(CORSMiddleware, allow_origins=list(get_settings().cors_origins), allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["X-API-Key", "Authorization", "Content-Type"], allow_credentials=False)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'; frame-src 'self' blob:; object-src 'self' blob:")
    return resp


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    s = get_settings()
    key = request.headers.get("x-api-key") or request.headers.get("authorization", "").removeprefix("Bearer ").strip() or None
    who = resolve_principal(key)
    host = request.client.host if request.client else "?"
    caller = f"user:{who.name}" if who and who.authenticated else f"host:{host}"
    if who is None:  # wrong or missing key: a tight limit of its own, so keys cannot be guessed quickly
        kind, per_minute = "bad-key", 20
    else:
        kind = kind_of(request.method, request.url.path)
        per_minute = {"uploads": s.rate_limit_uploads, "writes": s.rate_limit_writes, "reads": s.rate_limit_reads}[kind]
    wait = limiter.take(caller, kind, per_minute)
    if wait:
        return JSONResponse({"detail": f"Too many requests. Try again in {int(wait) + 1} seconds."}, status_code=429, headers={"Retry-After": str(int(wait) + 1)})
    return await call_next(request)


app.include_router(dataset_api.router)


# ------------------------------------------------------------------ helpers
def _owned(db, wid: str, principal: Principal) -> Workflow:
    wf = db.get(Workflow, wid)
    if not wf or (principal.authenticated and wf.owner != principal.name):
        raise HTTPException(404, "Workflow not found")  # 404 (not 403) so ids are not enumerable
    return wf


def _summary(wf: Workflow) -> dict:
    return {"id": wf.id, "filename": wf.filename, "status": wf.status, "current_node": wf.current_node, "page_count": wf.page_count,
            "overall_risk_score": wf.overall_risk_score, "risk_band": wf.risk_band, "contract_type": wf.contract_type, "provider": wf.provider,
            "model": wf.model, "mock": bool(wf.is_mock), "error": wf.error, "attempt": wf.attempt, "batch_id": wf.batch_id,
            "created_at": wf.created_at.isoformat() if wf.created_at else None, "finished_at": wf.finished_at.isoformat() if wf.finished_at else None}


def _report(wf: Workflow) -> dict:
    if not wf.report_json:
        raise HTTPException(409, f"No report yet (status: {wf.status}).")
    return json.loads(wf.report_json)


class ObjectiveIn(BaseModel):
    human_review: str | None = None
    enable_research: bool | None = None
    enable_negotiation: bool | None = None
    max_verification_loops: int | None = Field(None, ge=0, le=3)


async def _read_upload(file: UploadFile):
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    try:
        return validate_pdf_upload(file.filename, data), data
    except UploadRejected as exc:
        raise HTTPException(exc.status, exc.message)


def _parse_objective(raw: str | None) -> dict | None:
    if not raw:
        return None
    try:
        return ObjectiveIn.model_validate_json(raw).model_dump(exclude_none=True)
    except Exception:
        raise HTTPException(422, "objective must be valid JSON matching the documented fields.")


# ------------------------------------------------------------------ health / settings
@app.get("/api/health")
def health():
    info = get_gateway().info()
    return {"status": "ok", "version": app.version, "provider": info["provider"], "model": info["model"], "mock": info["mock"]}


@app.get("/api/settings")
def read_settings(_: Principal = Depends(get_principal)):
    s, info = get_settings(), get_gateway().info()
    return {"preferences": services.get_preferences(),
            "runtime": {"provider": info["provider"], "model": info["model"], "mock": info["mock"], "sends_documents_to": info["sends_documents_to"],
                        "api_key_configured": bool(s.llm_api_key), "auth_enabled": s.auth_enabled, "max_upload_mb": s.max_upload_mb, "max_pages": s.max_pages,
                        "embeddings": s.embeddings_provider, "cuad_model": (get_extractor().name if get_extractor() else None), "traces_sent_to": tracing_destination(),
                        "rate_limits_per_minute": {"uploads": s.rate_limit_uploads, "writes": s.rate_limit_writes, "reads": s.rate_limit_reads}, "ocr_enabled": s.ocr_enabled, "node_timeout_s": s.node_timeout_s},
            "note": "Provider, model and API keys are configured through environment variables only; they are never stored in or returned by the API."}


@app.put("/api/settings")
def write_settings(body: dict, principal: Principal = Depends(get_principal)):
    try:
        prefs = services.set_preferences(body)
        audit.record(principal.name, "settings_changed", "settings", **{k: body[k] for k in body if k in services.PREF_KEYS})
        return {"preferences": prefs}
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.get("/api/tools")
def list_tools(_: Principal = Depends(get_principal)):
    return registry.list()


# ------------------------------------------------------------------ workflows
@app.post("/api/workflows", status_code=202)
async def create_workflow(file: UploadFile = File(...), objective: str | None = Form(None), principal: Principal = Depends(get_principal)):
    upload, data = await _read_upload(file)
    wid = services.create_workflow(principal, upload, data, _parse_objective(objective))
    audit.record(principal.name, "contract_uploaded", wid, filename=upload.display_name, pages=upload.page_count)
    return {"id": wid, "status": "queued", "filename": upload.display_name, "pages": upload.page_count}


@app.get("/api/workflows")
def list_workflows(status: str | None = None, limit: int = Query(100, le=500), principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        q = db.query(Workflow)
        if principal.authenticated:
            q = q.filter(Workflow.owner == principal.name)
        if status:
            q = q.filter(Workflow.status == status)
        return [_summary(w) for w in q.order_by(Workflow.created_at.desc()).limit(limit).all()]


@app.get("/api/workflows/{wid}")
def get_workflow(wid: str, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        return _summary(_owned(db, wid, principal))


@app.get("/api/workflows/{wid}/events")
def workflow_events(wid: str, after: int = 0, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        wf = _owned(db, wid, principal)
        status = wf.status
    return {"status": status, "events": fetch_events(wid, after_id=after)}


@app.get("/api/workflows/{wid}/graph")
def workflow_graph(wid: str, principal: Principal = Depends(get_principal)):
    """Static topology (from the compiled graph) plus per-node state derived only from recorded events."""
    with SessionLocal() as db:
        _owned(db, wid, principal)
    topo = get_graph().get_graph(xray=True)
    nodes = [{"id": n} for n in topo.nodes]
    edges = [{"source": e.source, "target": e.target, "conditional": bool(e.conditional)} for e in topo.edges]
    state: dict[str, dict] = {}
    for ev in fetch_events(wid, limit=5000):
        n = ev.get("node") or ""
        if ev["type"] in {"node_started", "node_completed", "node_failed", "node_retry"} and n:
            d = state.setdefault(n, {"runs": 0, "status": "idle", "duration_ms": 0, "retries": 0})
            if ev["type"] == "node_started":
                d["runs"] += 1
                d["status"] = "running"
            elif ev["type"] == "node_completed":
                d["status"] = "completed"
                d["duration_ms"] += ev["data"].get("duration_ms", 0)
            elif ev["type"] == "node_failed":
                d["status"] = "failed"
            else:
                d["retries"] += 1
    return {"nodes": nodes, "edges": edges, "node_state": state, "mermaid": topo.draw_mermaid()}


@app.get("/api/workflows/{wid}/pdf")
def workflow_source_pdf(wid: str, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        wf = _owned(db, wid, principal)
        path = Path(wf.stored_path)
    if not path.exists():
        raise HTTPException(404, "The source file was removed (retention policy).")
    return FileResponse(path, media_type="application/pdf", headers={"Content-Disposition": "inline"})


def _source_path(wid: str, principal: Principal) -> Path:
    with SessionLocal() as db:
        wf = _owned(db, wid, principal)
        path = Path(wf.stored_path)
    if not path.exists():
        raise HTTPException(404, "The source file was removed (retention policy).")
    return path


@app.get("/api/workflows/{wid}/page/{page}.png")
def workflow_page_image(wid: str, page: int, scale: float = Query(1.6, ge=0.5, le=3.0), principal: Principal = Depends(get_principal)):
    path = _source_path(wid, principal)
    try:
        png = pagetools.render_page_png(path, page, scale)
    except IndexError:
        raise HTTPException(404, "Page not found") from None
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@app.get("/api/workflows/{wid}/evidence")
def workflow_evidence(wid: str, principal: Principal = Depends(get_principal)):
    """Where every quoted passage sits on the page: clause evidence by clause id, conflict passages by "<conflict id>:<n>"."""
    path = _source_path(wid, principal)
    with SessionLocal() as db:
        wf = _owned(db, wid, principal)
        rep = json.loads(wf.report_json) if wf.report_json else None
    if rep is None:
        rep = pending_review(wid) or {}
    items = {c["id"]: (c["evidence"]["page"], c["evidence"]["quote"]) for c in rep.get("clauses", [])}
    for x in rep.get("conflicts", []):
        items.update({f"{x['id']}:{i}": (q["page"], q["quote"]) for i, q in enumerate(x.get("passages", []))})
    return pagetools.locate_many(path, items)


@app.get("/api/portfolio")
def portfolio(limit: int = Query(40, ge=1, le=200), principal: Principal = Depends(get_principal)):
    """Recent workflows with the severity of every finding, for the dashboard's per-contract strips."""
    with SessionLocal() as db:
        q = db.query(Workflow)
        if principal.authenticated:
            q = q.filter(Workflow.owner == principal.name)
        out = []
        for w in q.order_by(Workflow.created_at.desc()).limit(limit).all():
            rep = json.loads(w.report_json) if w.report_json else {}
            out.append({**_summary(w), "findings": [{"type": r["clause_type"], "score": r["severity_score"], "severity": r["severity"]} for r in rep.get("risks", [])],
                        "conflicts": len(rep.get("conflicts", [])), "missing": len(rep.get("missing_clauses", []))})
        return out


@app.get("/api/agent-stats")
def agent_stats(principal: Principal = Depends(get_principal)):
    """Per-node aggregates computed from recorded events across the caller's workflows. Nothing is estimated."""
    from database.models import WorkflowEvent
    with SessionLocal() as db:
        wq = db.query(Workflow.id)
        if principal.authenticated:
            wq = wq.filter(Workflow.owner == principal.name)
        ids = [r[0] for r in wq.all()]
        rows = db.query(WorkflowEvent).filter(WorkflowEvent.workflow_id.in_(ids)).filter(
            WorkflowEvent.type.in_(["node_completed", "node_failed", "node_retry", "llm_call", "tool_call"])).all() if ids else []
    agg: dict[str, dict] = {}
    for r in rows:
        node = (r.node or "").split(":")[-1]
        if not node or node == "supervisor":
            continue
        d = agg.setdefault(node, {"node": node, "runs": 0, "failures": 0, "retries": 0, "total_ms": 0, "llm_calls": 0, "tool_calls": 0})
        try:
            data = json.loads(r.payload or "{}")
        except ValueError:
            data = {}
        if r.type == "node_completed":
            d["runs"] += 1
            d["total_ms"] += int(data.get("duration_ms") or 0)
        elif r.type == "node_failed":
            d["failures"] += 1
        elif r.type == "node_retry":
            d["retries"] += 1
        elif r.type == "llm_call":
            d["llm_calls"] += 1
        elif r.type == "tool_call":
            d["tool_calls"] += 1
    out = []
    for d in agg.values():
        d["avg_ms"] = round(d["total_ms"] / d["runs"]) if d["runs"] else None
        out.append(d)
    return sorted(out, key=lambda x: -x["runs"])


@app.delete("/api/workflows/{wid}")
def remove_workflow(wid: str, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        _owned(db, wid, principal)
        if db.get(Workflow, wid).status == "running":
            raise HTTPException(409, "The review is running. Cancel it first.")
    services.delete_workflow(wid)
    audit.record(principal.name, "review_deleted", wid)
    return {"deleted": wid}


@app.post("/api/workflows/{wid}/cancel", status_code=202)
def cancel(wid: str, principal: Principal = Depends(get_principal)):
    """Stops after the current step or model call. Finished steps are kept, so the review can be resumed."""
    with SessionLocal() as db:
        _owned(db, wid, principal)
    status = cancel_workflow(wid)
    if status is None:
        raise HTTPException(409, "The review has already ended.")
    audit.record(principal.name, "review_cancelled", wid)
    return {"id": wid, "status": status}


# ------------------------------------------------------------------ notes
class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    clause_id: str | None = Field(None, max_length=40)
    page: int | None = Field(None, ge=1)


def _note(n: ReviewNote) -> dict:
    return {"id": n.id, "clause_id": n.clause_id, "page": n.page, "body": n.body, "author": n.author, "created_at": n.created_at.isoformat() + "+00:00"}


@app.get("/api/workflows/{wid}/notes")
def list_notes(wid: str, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        _owned(db, wid, principal)
        return [_note(n) for n in db.query(ReviewNote).filter(ReviewNote.workflow_id == wid).order_by(ReviewNote.id)]


@app.post("/api/workflows/{wid}/notes", status_code=201)
def add_note(wid: str, note: NoteIn, principal: Principal = Depends(get_principal)):
    body = note.body.strip()
    if not body:
        raise HTTPException(422, "The note is empty.")
    with SessionLocal() as db:
        _owned(db, wid, principal)
        row = ReviewNote(workflow_id=wid, clause_id=note.clause_id, page=note.page, body=body, author=principal.name)
        db.add(row)
        db.commit()
        out = _note(row)
    audit.record(principal.name, "note_added", wid, clause_id=note.clause_id, page=note.page)
    return out


@app.delete("/api/workflows/{wid}/notes/{nid}")
def delete_note(wid: str, nid: int, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        _owned(db, wid, principal)
        row = db.get(ReviewNote, nid)
        if row is None or row.workflow_id != wid:
            raise HTTPException(404, "Note not found")
        db.delete(row)
        db.commit()
    audit.record(principal.name, "note_deleted", wid)
    return {"deleted": nid}


# ------------------------------------------------------------------ audit log and operations
@app.get("/api/audit")
def audit_log(target: str | None = None, before: int | None = None, limit: int = Query(100, ge=1, le=500), principal: Principal = Depends(get_principal)):
    return audit.entries(actor=principal.name if principal.authenticated else None, target=target, before=before, limit=limit)


@app.get("/api/observability")
def operations(principal: Principal = Depends(get_principal)):
    return observability.compute(principal.name if principal.authenticated else None)


@app.post("/api/workflows/{wid}/retry", status_code=202)
def retry_workflow(wid: str, mode: str = Query("resume", pattern="^(resume|restart)$"), principal: Principal = Depends(get_principal)):
    """resume: continue from the last checkpoint. restart: new attempt on a fresh thread."""
    with SessionLocal() as db:
        wf = _owned(db, wid, principal)
        if wf.status in ACTIVE:
            raise HTTPException(409, "Workflow is already running.")
        if wf.status == "awaiting_review":
            raise HTTPException(409, "Workflow is waiting for a review decision; submit one instead.")
        if not Path(wf.stored_path).exists():
            raise HTTPException(409, "The source file is no longer available.")
        if mode == "restart":
            wf.attempt = (wf.attempt or 1) + 1
            wf.status, wf.error, wf.report_json, wf.finished_at = "queued", "", None, None
        else:
            wf.status, wf.error = "running", ""
        db.commit()
    submit(wid, from_checkpoint=(mode == "resume"))
    audit.record(principal.name, f"review_{mode}ed" if mode == "restart" else "review_resumed", wid)
    return {"id": wid, "mode": mode}


# ------------------------------------------------------------------ human review
@app.get("/api/workflows/{wid}/review")
def review_pending(wid: str, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        _owned(db, wid, principal)
    data = pending_review(wid)
    if data is None:
        raise HTTPException(409, "Workflow is not awaiting review.")
    return data


@app.post("/api/workflows/{wid}/review", status_code=202)
def review_submit(wid: str, decision: ReviewDecision, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        wf = _owned(db, wid, principal)
        if wf.status != "awaiting_review":
            raise HTTPException(409, "Workflow is not awaiting review.")
        wf.status = "running"
        db.commit()
    payload = decision.model_dump()
    if principal.authenticated:
        payload["reviewer"] = principal.name  # never trust a client-supplied identity when auth is on
    submit(wid, resume=payload)
    audit.record(principal.name, "review_decided", wid, outcome=decision.submit_action, clauses=len(decision.clauses), risks=len(decision.risks), approve_rest=decision.approve_all_remaining)
    return {"id": wid, "status": "resuming"}


# ------------------------------------------------------------------ reports
@app.get("/api/workflows/{wid}/report")
def get_workflow_report(wid: str, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        return _report(_owned(db, wid, principal))


@app.get("/api/workflows/{wid}/report.pdf")
def get_workflow_report_pdf(wid: str, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        wf = _owned(db, wid, principal)
        report = _report(wf)
    audit.record(principal.name, "report_downloaded", wid, format="pdf")
    return Response(render_pdf(report), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="lexigraph-{wid[:8]}.pdf"'})


@app.get("/api/workflows/{wid}/report.docx")
def get_workflow_report_docx(wid: str, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        wf = _owned(db, wid, principal)
        report = _report(wf)
    audit.record(principal.name, "report_downloaded", wid, format="docx")
    out = get_settings().reports_dir / f"{wid}.docx"
    generate_docx_report(to_legacy_shape(report), out)
    return FileResponse(out, filename=f"lexigraph-{wid[:8]}.docx", media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@app.get("/api/compare")
def compare(a: str, b: str, principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        ra, rb = _report(_owned(db, a, principal)), _report(_owned(db, b, principal))
    return compare_reports(ra, rb)


# ------------------------------------------------------------------ batches
@app.post("/api/batches", status_code=202)
async def create_batch(files: list[UploadFile] = File(...), name: str = Form("Batch"), objective: str | None = Form(None),
                       principal: Principal = Depends(get_principal)):
    if not 1 <= len(files) <= 25:
        raise HTTPException(422, "A batch must contain 1 to 25 PDF files.")
    obj = _parse_objective(objective)
    accepted, rejected = [], []
    bid = services.create_batch(principal, name)
    for f in files:
        try:
            upload, data = await _read_upload(f)
        except HTTPException as exc:
            rejected.append({"filename": f.filename, "reason": exc.detail})
            continue
        accepted.append({"id": services.create_workflow(principal, upload, data, obj, batch_id=bid), "filename": upload.display_name})
    audit.record(principal.name, "batch_uploaded", bid, accepted=len(accepted), rejected=len(rejected))
    return {"batch_id": bid, "accepted": accepted, "rejected": rejected}


@app.get("/api/batches")
def list_batches(principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        q = db.query(Batch)
        if principal.authenticated:
            q = q.filter(Batch.owner == principal.name)
        out = []
        for b in q.order_by(Batch.created_at.desc()).limit(100):
            wfs = db.query(Workflow).filter(Workflow.batch_id == b.id).all()
            counts: dict[str, int] = {}
            for w in wfs:
                counts[w.status] = counts.get(w.status, 0) + 1
            out.append({"id": b.id, "name": b.name, "created_at": b.created_at.isoformat(), "total": len(wfs), "by_status": counts,
                        "workflows": [_summary(w) for w in wfs]})
        return out


@app.post("/api/batches/{bid}/retry", status_code=202)
def retry_batch(bid: str, principal: Principal = Depends(get_principal)):
    """Resume every failed or cancelled review of a batch. The others are left alone."""
    with SessionLocal() as db:
        b = db.get(Batch, bid)
        if not b or (principal.authenticated and b.owner != principal.name):
            raise HTTPException(404, "Batch not found")
        ids = []
        for w in db.query(Workflow).filter(Workflow.batch_id == bid, Workflow.status.in_(["failed", "cancelled"])):
            if Path(w.stored_path).exists():
                w.status, w.error = "running", ""
                ids.append(w.id)
        db.commit()
    for i in ids:
        submit(i, from_checkpoint=True)
    audit.record(principal.name, "batch_retried", bid, reviews=len(ids))
    return {"batch_id": bid, "retried": ids}


# ------------------------------------------------------------------ feedback dataset
@app.get("/api/feedback")
def export_feedback(format: str = Query("json", pattern="^(json|jsonl)$"), principal: Principal = Depends(get_principal)):
    """Reviewer corrections as an evaluation dataset. Nothing is retrained automatically."""
    with SessionLocal() as db:
        q = db.query(FeedbackEvent)
        owned = {w.id for w in db.query(Workflow).filter(Workflow.owner == principal.name)} if principal.authenticated else None
        rows = [r for r in q.order_by(FeedbackEvent.id).all() if owned is None or r.workflow_id in owned]
    items = [{"id": r.id, "workflow_id": r.workflow_id, "ts": r.ts.isoformat(), "reviewer": r.reviewer, "target_kind": r.target_kind, "target_id": r.target_id,
              "action": r.action, "original": json.loads(r.original_json or "{}"), "corrected": json.loads(r.corrected_json or "{}"), "note": r.note,
              "verified": bool(r.verified)} for r in rows]
    if format == "jsonl":
        return Response("\n".join(json.dumps(i, ensure_ascii=False) for i in items), media_type="application/x-ndjson")
    return {"count": len(items), "items": items}


# ------------------------------------------------------------------ v1 compatible reference + legacy reports
@app.get("/api/stats")
def get_stats(principal: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        wq = db.query(Workflow)
        if principal.authenticated:
            wq = wq.filter(Workflow.owner == principal.name)
        wfs = wq.all()
        done = [w for w in wfs if w.report_json]
        by_band: dict[str, int] = {}
        for w in done:
            by_band[w.risk_band] = by_band.get(w.risk_band, 0) + 1
        return {"total_clause_types": db.query(ClauseType).count(), "total_examples": db.query(ClauseExample).count(),
                "total_contracts": db.query(AnalyzedContract).count() + len(done), "workflows_total": len(wfs),
                "workflows_by_status": {s: sum(1 for w in wfs if w.status == s) for s in {w.status for w in wfs}},
                "pending_review": sum(1 for w in wfs if w.status == "awaiting_review"), "risk_by_band": by_band,
                "avg_risk": round(sum(w.overall_risk_score or 0 for w in done) / len(done), 2) if done else None}


@app.get("/api/clause-types")
def list_clause_types(_: Principal = Depends(get_principal)):
    """The 41 categories. Works without the optional ``setup_cuad.py`` step."""
    from agents.cuad import CUAD_TYPES, DEFAULT_RISK_CATEGORY

    with SessionLocal() as db:
        if not db.query(ClauseType).count():
            return [{"id": i, "name": n, "description": d, "risk_category": DEFAULT_RISK_CATEGORY.get(n, "MEDIUM"), "example_count": 0} for i, (n, d) in enumerate(CUAD_TYPES.items(), 1)]
        return [{"id": t.id, "name": t.name, "description": t.description, "risk_category": t.risk_category, "example_count": len(t.examples)}
                for t in db.query(ClauseType).order_by(ClauseType.id)]


@app.get("/api/clause-examples/{clause_type_id}")
def clause_examples(clause_type_id: int, limit: int = Query(10, le=50), _: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        ct = db.get(ClauseType, clause_type_id)
        if not ct:
            raise HTTPException(404, "Clause type not found")
        ex = db.query(ClauseExample).filter(ClauseExample.clause_type_id == clause_type_id).limit(limit).all()
        return {"clause_type": ct.name, "risk_category": ct.risk_category,
                "examples": [{"id": e.id, "source_contract": e.source_contract, "text_span": e.text_span[:500]} for e in ex]}


@app.get("/api/legacy-reports")
def legacy_list(_: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        return [{"id": r.id, "filename": r.filename, "upload_date": r.upload_date.isoformat() if r.upload_date else None,
                 "overall_risk_score": r.overall_risk_score, "page_count": r.page_count} for r in db.query(AnalyzedContract).order_by(AnalyzedContract.upload_date.desc())]


@app.get("/api/legacy-reports/{rid}")
def legacy_get(rid: int, _: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        r = db.get(AnalyzedContract, rid)
        if not r:
            raise HTTPException(404, "Report not found")
        return legacy_to_view(r.id, r.filename, r.upload_date, json.loads(r.report_json))


@app.get("/api/legacy-reports/{rid}/download")
def legacy_docx(rid: int, _: Principal = Depends(get_principal)):
    with SessionLocal() as db:
        r = db.get(AnalyzedContract, rid)
        if not r:
            raise HTTPException(404, "Report not found")
        data = json.loads(r.report_json)
    out = get_settings().reports_dir / f"legacy-{rid}.docx"
    generate_docx_report(data, out)
    return FileResponse(out, filename=f"legacy-report-{rid}.docx", media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ------------------------------------------------------------------ frontend
# Windows can map .js to text/plain in its registry, which browsers refuse to run as a module.
for _ext, _type in {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".webp": "image/webp"}.items():
    mimetypes.add_type(_type, _ext)
if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index():
    page = FRONTEND / "index.html"
    if not page.exists():
        return JSONResponse({"detail": "Frontend not built. API docs at /docs"})
    return HTMLResponse(page.read_text(encoding="utf-8"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")), reload=False)
