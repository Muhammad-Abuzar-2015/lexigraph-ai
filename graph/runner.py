"""Executes workflows on a bounded thread pool and keeps the ``workflows`` table in sync.

* start / resume / retry / restart all go through ``execute``.
* A workflow that pauses at ``human_review`` ends the stream with an ``__interrupt__`` marker;
  it is stored as ``awaiting_review`` and resumed later with ``Command(resume=decision)``.
* Because state lives in the SQLite checkpointer, a paused or crashed workflow can be resumed
  by a fresh process.
"""
from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from langgraph.types import Command

from core import cancel
from core.events import emit, usage_from_events
from core.llm import LLMConfigError, forget_waits, get_gateway
from core.logging import get_logger, redact
from core.runtime import current_node, current_workflow
from core.settings import get_settings
from database.connection import SessionLocal
from database.models import Workflow
from graph.build import get_graph
from graph.state import ReviewObjective

log = get_logger("legallens.runner")
_pool: ThreadPoolExecutor | None = None
_pool_lock = threading.Lock()


def _executor() -> ThreadPoolExecutor:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=get_settings().max_parallel_workflows, thread_name_prefix="workflow")
        return _pool


def thread_id(wf: Workflow | str, attempt: int = 1) -> str:
    wid = wf.id if isinstance(wf, Workflow) else wf
    att = wf.attempt if isinstance(wf, Workflow) else attempt
    return wid if att <= 1 else f"{wid}-r{att}"


def _set(wf_id: str, **fields) -> None:
    with SessionLocal() as db:
        wf = db.get(Workflow, wf_id)
        if wf:
            for k, v in fields.items():
                setattr(wf, k, v)
            wf.updated_at = datetime.now(timezone.utc)
            db.commit()


def initial_state(wf: Workflow) -> dict:
    obj = ReviewObjective.from_settings(json.loads(wf.objective_json or "{}"))
    return {
        "workflow_id": wf.id, "file_path": wf.stored_path, "filename": wf.filename, "objective": obj.model_dump(),
        "stage_done": {}, "warnings": [], "errors": [], "retries": {}, "verification_loops": 0, "review_loops": 0, "reanalyze_pages": [],
    }


def submit(workflow_id: str, resume: dict | None = None, from_checkpoint: bool = False) -> None:
    """Queue a workflow run (non-blocking)."""
    _executor().submit(execute, workflow_id, resume, from_checkpoint)


def execute(workflow_id: str, resume: dict | None = None, from_checkpoint: bool = False) -> str:
    """Run (or continue) a workflow synchronously. Returns the final status."""
    graph = get_graph()
    with SessionLocal() as db:
        wf = db.get(Workflow, workflow_id)
        if not wf:
            raise KeyError(workflow_id)
        if wf.status == "cancelled":
            return "cancelled"  # cancelled while it was still waiting in the queue
        tid, attempt = thread_id(wf), wf.attempt
        first = wf.status == "queued"
        state0 = initial_state(wf) if first else None
    config = {"configurable": {"thread_id": tid}, "recursion_limit": 80}
    tok_w, tok_n = current_workflow.set(workflow_id), current_node.set("runner")
    try:
        _set(workflow_id, status="running", error="")
        gw = get_gateway()
        info = gw.info()
        _set(workflow_id, provider=info["provider"], model=info["model"], is_mock=info["mock"])
        if resume is not None:
            emit("workflow_resumed", node="runner", attempt=attempt)
            payload: object = Command(resume=resume)
        elif from_checkpoint:
            emit("workflow_resumed", node="runner", attempt=attempt, reason="resume from last checkpoint")
            payload = None
        else:
            emit("workflow_started", node="runner", attempt=attempt, provider=info["provider"], model=info["model"], mock=info["mock"],
                 sends_documents_to=info["sends_documents_to"])
            payload = state0
        interrupted = False
        for chunk in graph.stream(payload, config, stream_mode="updates"):
            if "__interrupt__" in chunk:
                interrupted = True
                reasons = chunk["__interrupt__"][0].value.get("reasons", []) if chunk["__interrupt__"] else []
                emit("interrupt", node="human_review", reasons=reasons)
        snapshot = graph.get_state(config)
        values = snapshot.values
        if interrupted or snapshot.next:
            _set(workflow_id, status="awaiting_review", current_node="human_review")
            emit("workflow_paused", node="human_review")
            return "awaiting_review"
        if values.get("status") == "failed" or not values.get("report"):
            err = "; ".join(values.get("errors", [])) or "Workflow ended without a report."
            _set(workflow_id, status="failed", error=redact(err)[:1000], finished_at=datetime.now(timezone.utc))
            emit("workflow_failed", node="runner", error=redact(err)[:300])
            return "failed"
        report = values["report"]
        usage = usage_from_events(workflow_id)
        status = report["run"]["status"]
        _set(workflow_id, status=status, model=report["run"]["model"], report_json=json.dumps(report, ensure_ascii=False), overall_risk_score=report["overall_risk_score"],
             risk_band=report["overall_risk_band"], contract_type=report["contract_type"], page_count=report["quality"]["page_count"],
             usage_json=json.dumps(usage), finished_at=datetime.now(timezone.utc), current_node="")
        emit("workflow_completed", node="runner", status=status, overall_risk_score=report["overall_risk_score"])
        return status
    except cancel.WorkflowCancelled:
        _set(workflow_id, status="cancelled", current_node="", error="Cancelled. Resume continues from the last finished step.", finished_at=datetime.now(timezone.utc))
        emit("workflow_cancelled", node="runner", attempt=attempt)
        return "cancelled"
    except LLMConfigError as exc:
        _fail(workflow_id, f"Model provider is not configured correctly: {exc}")
        return "failed"
    except Exception as exc:
        log.exception("workflow %s failed", workflow_id)
        _fail(workflow_id, f"{type(exc).__name__}: {exc}")
        return "failed"
    finally:
        cancel.clear(workflow_id)
        forget_waits(workflow_id)
        current_workflow.reset(tok_w)
        current_node.reset(tok_n)


def _fail(workflow_id: str, message: str) -> None:
    msg = redact(message)[:1000]
    _set(workflow_id, status="failed", error=msg, finished_at=datetime.now(timezone.utc))
    emit("workflow_failed", node="runner", workflow_id=workflow_id, error=msg[:300])


def cancel_workflow(workflow_id: str) -> str | None:
    """Returns the new status, or None if the review has already ended."""
    with SessionLocal() as db:
        wf = db.get(Workflow, workflow_id)
        if wf is None or wf.status not in {"queued", "running", "awaiting_review"}:
            return None
        if wf.status == "running":
            cancel.request(workflow_id)
            return "cancelling"
        wf.status, wf.current_node, wf.finished_at = "cancelled", "", datetime.now(timezone.utc)
        wf.error = "Cancelled before it started. Restart to run it." if wf.report_json is None and not _has_checkpoint(wf) else "Cancelled. Resume continues from the last finished step."
        db.commit()
    emit("workflow_cancelled", node="runner", workflow_id=workflow_id)
    return "cancelled"


def _has_checkpoint(wf: Workflow) -> bool:
    return bool(get_graph().get_state({"configurable": {"thread_id": thread_id(wf)}}).values)


def pending_review(workflow_id: str) -> dict | None:
    """Return the data a reviewer needs while the workflow is paused."""
    with SessionLocal() as db:
        wf = db.get(Workflow, workflow_id)
        if not wf or wf.status != "awaiting_review":
            return None
        tid = thread_id(wf)
    snap = get_graph().get_state({"configurable": {"thread_id": tid}})
    v = snap.values
    interrupts = [i.value for t in snap.tasks for i in getattr(t, "interrupts", [])]
    return {
        "request": interrupts[0] if interrupts else {},
        "clauses": v.get("clauses", []), "risks": v.get("risks", []), "negotiation": v.get("negotiation", []),
        "missing": v.get("missing", []), "conflicts": v.get("conflicts", []), "verification": v.get("verification", {}),
        "document_quality": v.get("document", {}).get("quality", {}),
    }


def recover_interrupted() -> int:
    """After a crash/restart, workflows that were 'running' have no live thread. Mark them resumable."""
    n = 0
    with SessionLocal() as db:
        for wf in db.query(Workflow).filter(Workflow.status.in_(["running", "queued"])).all():
            wf.status, wf.error = "failed", "Interrupted by a server restart. Use Resume to continue from the last checkpoint."
            n += 1
        db.commit()
    return n
