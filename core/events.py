"""Execution event log.

Every event is written by the code that actually did the work (node wrapper, tool
registry, LLM gateway). The UI's Agent Observatory only ever renders rows from this table.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from core.runtime import current_node, current_workflow
from database.connection import SessionLocal
from database.models import WorkflowEvent

EVENT_TYPES = {
    "workflow_started", "workflow_resumed", "workflow_completed", "workflow_failed",
    "workflow_paused", "node_started", "node_completed", "node_failed", "node_retry",
    "tool_call", "llm_call", "route", "warning", "interrupt", "review_action", "note",
    "structured_output", "workflow_cancelled",
}


def emit(event_type: str, node: str | None = None, workflow_id: str | None = None, **payload: Any) -> int:
    wf = workflow_id or current_workflow.get()
    if wf is None:
        return -1
    with SessionLocal() as db:
        ev = WorkflowEvent(
            workflow_id=wf,
            type=event_type,
            node=node or current_node.get() or "",
            payload=json.dumps(payload, default=str, ensure_ascii=False),
            ts=datetime.now(timezone.utc),
        )
        db.add(ev)
        db.commit()
        return ev.id


def fetch_events(workflow_id: str, after_id: int = 0, limit: int = 500) -> list[dict]:
    with SessionLocal() as db:
        rows = db.execute(
            select(WorkflowEvent)
            .where(WorkflowEvent.workflow_id == workflow_id, WorkflowEvent.id > after_id)
            .order_by(WorkflowEvent.id)
            .limit(limit)
        ).scalars().all()
        return [
            {
                "id": r.id,
                "ts": r.ts.replace(tzinfo=timezone.utc).isoformat() if r.ts else None,
                "type": r.type,
                "node": r.node,
                "data": json.loads(r.payload or "{}"),
            }
            for r in rows
        ]


def usage_from_events(workflow_id: str) -> dict:
    """Aggregate token usage from the llm_call events of one workflow."""
    prompt = completion = calls = 0
    sources: set[str] = set()
    by_node: dict[str, dict[str, int]] = {}
    for ev in fetch_events(workflow_id, 0, 100000):
        if ev["type"] != "llm_call":
            continue
        d = ev["data"]
        calls += 1
        p, c = int(d.get("prompt_tokens") or 0), int(d.get("completion_tokens") or 0)
        prompt += p
        completion += c
        sources.add(d.get("token_source", "estimated"))
        n = by_node.setdefault(ev["node"] or "-", {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0})
        n["calls"] += 1
        n["prompt_tokens"] += p
        n["completion_tokens"] += c
    source = "none" if not calls else ("provider" if sources == {"provider"} else "estimated")
    return {
        "llm_calls": calls,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "token_source": source,
        "by_node": by_node,
    }
