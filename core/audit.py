"""Append-only record of who did what. Holds identifiers and outcomes, never contract text or keys."""
from __future__ import annotations

import json

from database.connection import SessionLocal
from database.models import AuditEntry


def record(actor: str, action: str, target: str = "", **detail) -> None:
    with SessionLocal() as db:
        db.add(AuditEntry(actor=actor[:100], action=action, target=target[:80], detail=json.dumps(detail, ensure_ascii=False, default=str)[:2000]))
        db.commit()


def entries(actor: str | None = None, target: str | None = None, before: int | None = None, limit: int = 100) -> list[dict]:
    with SessionLocal() as db:
        q = db.query(AuditEntry)
        if actor:
            q = q.filter(AuditEntry.actor == actor)
        if target:
            q = q.filter(AuditEntry.target == target)
        if before:
            q = q.filter(AuditEntry.id < before)
        return [{"id": r.id, "ts": r.ts.isoformat() + "+00:00", "actor": r.actor, "action": r.action, "target": r.target, "detail": json.loads(r.detail or "{}")}
                for r in q.order_by(AuditEntry.id.desc()).limit(limit).all()]
