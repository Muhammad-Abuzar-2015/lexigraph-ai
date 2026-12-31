"""Application services used by the routes (kept free of FastAPI types)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from core.logging import get_logger
from core.security import Principal, ValidatedUpload, store_upload
from core.settings import get_settings
from database.connection import SessionLocal
from database.models import AppSetting, Batch, Workflow
from graph.runner import submit, thread_id
from graph.state import ReviewObjective

log = get_logger("legallens.services")
PREF_KEYS = {"human_review": str, "enable_research": bool, "enable_negotiation": bool, "max_verification_loops": int, "retention_days": int}


def get_preferences() -> dict:
    s = get_settings()
    prefs = {"human_review": s.human_review, "enable_research": s.enable_research, "enable_negotiation": s.enable_negotiation,
             "max_verification_loops": s.max_verification_loops, "retention_days": s.retention_days}
    with SessionLocal() as db:
        for row in db.query(AppSetting).all():
            if row.key in PREF_KEYS:
                try:
                    prefs[row.key] = json.loads(row.value)
                except ValueError:
                    pass
    return prefs


def set_preferences(updates: dict) -> dict:
    with SessionLocal() as db:
        for k, v in updates.items():
            if k not in PREF_KEYS:
                continue
            if k == "human_review" and v not in {"always", "on_flags", "never"}:
                raise ValueError("human_review must be always, on_flags or never")
            if k in {"max_verification_loops", "retention_days"} and not (isinstance(v, int) and 0 <= v <= 3650):
                raise ValueError(f"{k} must be a non-negative integer")
            row = db.get(AppSetting, k)
            if row:
                row.value = json.dumps(v)
            else:
                db.add(AppSetting(key=k, value=json.dumps(v)))
        db.commit()
    return get_preferences()


def create_workflow(principal: Principal, upload: ValidatedUpload, data: bytes, objective: dict | None, batch_id: str | None = None) -> str:
    path = store_upload(data)
    prefs = get_preferences()
    merged = {k: prefs[k] for k in ("human_review", "enable_research", "enable_negotiation", "max_verification_loops")}
    merged.update({k: v for k, v in (objective or {}).items() if v is not None})
    obj = ReviewObjective.model_validate(merged)
    wid = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(Workflow(id=wid, owner=principal.name, batch_id=batch_id, filename=upload.display_name, file_sha256=upload.sha256,
                        stored_path=str(path), status="queued", page_count=upload.page_count, objective_json=obj.model_dump_json()))
        db.commit()
    submit(wid)
    return wid


def create_batch(principal: Principal, name: str) -> str:
    bid = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(Batch(id=bid, owner=principal.name, name=name[:200]))
        db.commit()
    return bid


def delete_workflow(wid: str) -> bool:
    from pathlib import Path

    from graph.build import get_checkpointer

    with SessionLocal() as db:
        wf = db.get(Workflow, wid)
        if not wf:
            return False
        tids = {thread_id(wid, a) for a in range(1, (wf.attempt or 1) + 1)}
        path = Path(wf.stored_path)
        db.delete(wf)
        db.commit()
    for t in tids:
        try:
            get_checkpointer().delete_thread(t)
        except Exception as exc:  # pragma: no cover
            log.warning("could not delete checkpoint thread: %s", type(exc).__name__)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    return True


def purge_expired() -> int:
    days = int(get_preferences().get("retention_days") or 0)
    if days <= 0:
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    with SessionLocal() as db:
        ids = [w.id for w in db.query(Workflow).filter(Workflow.created_at < cutoff, Workflow.status.notin_(["running", "queued", "awaiting_review"])).all()]
    return sum(1 for i in ids if delete_workflow(i))
