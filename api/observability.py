"""Operational figures, all computed from recorded events. Anything that was not measured is returned as null."""
from __future__ import annotations

import json
import statistics as st
from collections import defaultdict

from database.connection import SessionLocal
from database.models import FeedbackEvent, Workflow, WorkflowEvent


def _spread(xs: list[float]) -> dict:
    xs = sorted(xs)
    return {"count": len(xs), "median_ms": round(st.median(xs)) if xs else None, "p95_ms": round(xs[min(len(xs) - 1, int(0.95 * len(xs)))]) if xs else None}


def _rate(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def compute(owner: str | None = None) -> dict:
    with SessionLocal() as db:
        q = db.query(Workflow)
        if owner:
            q = q.filter(Workflow.owner == owner)
        wfs = {w.id: w for w in q.all()}
        evs = [e for e in db.query(WorkflowEvent).filter(WorkflowEvent.type != "node_started").all() if e.workflow_id in wfs]
        fb = [f for f in db.query(FeedbackEvent).all() if f.workflow_id in wfs]
    status: dict[str, int] = defaultdict(int)
    for w in wfs.values():
        status[w.status] += 1
    ended = sum(status[s] for s in ("completed", "completed_with_warnings", "failed"))
    nodes, node_fail, node_retry = defaultdict(list), defaultdict(int), defaultdict(int)
    llm, tools = defaultdict(lambda: {"ms": [], "in": 0, "out": 0}), defaultdict(lambda: {"ms": [], "errors": 0})
    bad_json = {1: 0, 2: 0}
    proposed = rejected = 0
    sources: set[str] = set()
    for e in evs:
        d = json.loads(e.payload or "{}")
        n = (e.node or "").split(":")[-1]
        if e.type == "node_completed":
            nodes[n].append(d.get("duration_ms", 0))
        elif e.type == "node_failed":
            node_fail[n] += 1
        elif e.type == "node_retry":
            node_retry[n] += 1
        elif e.type == "llm_call":
            t = llm[d.get("task", "?")]
            t["ms"].append(d.get("latency_ms", 0))
            t["in"] += int(d.get("prompt_tokens") or 0)
            t["out"] += int(d.get("completion_tokens") or 0)
            sources.add(d.get("token_source", "estimated"))
        elif e.type == "tool_call":
            t = tools[d.get("tool", "?")]
            t["ms"].append(d.get("duration_ms", 0))
            t["errors"] += d.get("status") != "ok"
        elif e.type == "structured_output":
            bad_json[int(d.get("attempt", 1))] += 1
        elif e.type == "note" and n == "classification" and "proposed" in d:
            proposed += d["proposed"]
            rejected += d["rejected"]
    calls = sum(len(t["ms"]) for t in llm.values())
    tin, tout = sum(t["in"] for t in llm.values()), sum(t["out"] for t in llm.values())
    from core.llm import get_gateway

    durations = [(w.finished_at - w.created_at).total_seconds() * 1000 for w in wfs.values() if w.finished_at and w.created_at and w.status.startswith("completed")]
    corrected = sum(f.action in {"reject", "edit", "override"} for f in fb)
    return {
        "reviews": {"total": len(wfs), "by_status": dict(status), "success_rate": _rate(ended - status["failed"], ended), "duration": _spread(durations)},
        "steps": sorted(({"node": n, **_spread(ms), "failures": node_fail[n], "retries": node_retry[n]} for n, ms in nodes.items()), key=lambda x: -(x["median_ms"] or 0)),
        "model": {"calls": calls, "prompt_tokens": tin, "completion_tokens": tout, "token_source": "provider" if sources == {"provider"} else "estimated" if sources else None,
                  "cost_usd": get_gateway().cost_usd(tin, tout) if calls else None, "tasks": [{"task": k, **_spread(t["ms"]), "prompt_tokens": t["in"], "completion_tokens": t["out"]} for k, t in sorted(llm.items())]},
        "tools": [{"tool": k, **_spread(t["ms"]), "errors": t["errors"]} for k, t in sorted(tools.items())],
        "quality": {"passages_proposed_by_language_model": proposed, "passages_not_in_document": rejected, "invented_quote_rate": _rate(rejected, proposed),
                    "replies_needing_repair": bad_json[1], "replies_unusable": bad_json[2], "structured_output_valid_first_time": _rate(calls - bad_json[1], calls),
                    "reviewer_decisions": len(fb), "reviewer_corrections": corrected, "correction_rate": _rate(corrected, len(fb))},
    }
