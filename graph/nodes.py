"""Node implementations + the instrumentation wrapper (events, timing, timeout, retry accounting)."""
from __future__ import annotations

import contextvars
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Callable

from langgraph.errors import GraphBubbleUp
from langgraph.types import interrupt

from agents.classification_agent import read_with_language_model, reconcile
from agents.conflict_agent import detect_conflicts
from agents.cuad_agent import run_cuad_model
from agents.missing_clause_agent import analyze_missing
from agents.negotiation_agent import build_negotiation
from agents.protections import find_protections
from agents.quality_agent import assure_quality
from agents.report_agent import assemble_report
from agents.research_agent import research_clauses, retrieve
from agents.risk_agent import assess_risks, score_risks
from agents.verification_agent import check_evidence, verify
from core import cancel
from core.events import emit
from core.llm import seconds_waited
from core.logging import redact
from core.runtime import current_node, current_workflow
from core.settings import get_settings
from graph.review import ReviewDecision, apply_review
from graph.state import ReviewObjective
from tools.registry import registry
import tools.builtin  # noqa: F401  (registers tools)


class NodeTimeout(Exception):
    pass


_attempts: dict[tuple[str, str], int] = defaultdict(int)
_attempt_lock = threading.Lock()


def _summarize(name: str, out: dict) -> dict:
    s: dict = {}
    for key in ("clauses", "risks", "missing", "conflicts", "research", "negotiation", "rejected_findings", "chunk_failures", "model_findings", "llm_findings", "risk_scores"):
        if key in out and isinstance(out[key], list):
            s[key] = len(out[key])
    if "verification" in out:
        v = out["verification"]
        s["verification_passed"] = v["passed"]
        s["issues"] = len(v["issues"])
    if "document" in out:
        s["pages"] = out["document"]["quality"]["page_count"]
        s["quality"] = out["document"]["quality"]["grade"]
    if "contract_type" in out:
        s["contract_type"] = out["contract_type"]
    return s


def instrumented(name: str, stage: str | None, fn: Callable[[dict], dict], *, skip_if_done: bool = False, timeout: int | None = None):
    """Wrap a node: emit started/completed/failed events, enforce a timeout, mark the stage as done.

    ``stage`` is None for a step that is only part of a stage; the step that completes the stage marks it."""

    def run(state: dict) -> dict:
        wf = state["workflow_id"]
        if skip_if_done and stage in (state.get("stage_done") or {}):
            return {}
        cancel.check(wf)
        t_out = timeout or get_settings().node_timeout_s
        tok_w, tok_n = current_workflow.set(wf), current_node.set(name)
        with _attempt_lock:
            _attempts[(wf, name)] += 1
            attempt = _attempts[(wf, name)]
        emit("node_started" if attempt == 1 else "node_retry", node=name, attempt=attempt)
        started = time.perf_counter()
        try:
            with ThreadPoolExecutor(max_workers=1) as ex:
                fut = ex.submit(contextvars.copy_context().run, fn, state)
                waited = seconds_waited(wf, name)
                while True:  # waiting for the provider's rate limit is not the step's own time
                    try:
                        out = fut.result(timeout=max(0.01, t_out + seconds_waited(wf, name) - waited - (time.perf_counter() - started)))
                        break
                    except FutureTimeout as exc:
                        if t_out + seconds_waited(wf, name) - waited - (time.perf_counter() - started) > 0:
                            continue
                        raise NodeTimeout(f"node '{name}' exceeded {t_out}s") from exc
            out = dict(out or {})
            if stage:
                out["stage_done"] = {stage: {"at": time.time(), "attempt": attempt}}
            emit("node_completed", node=name, duration_ms=int((time.perf_counter() - started) * 1000), attempt=attempt, **_summarize(name, out))
            return out
        except (GraphBubbleUp, cancel.WorkflowCancelled):
            raise
        except Exception as exc:
            emit("node_failed", node=name, duration_ms=int((time.perf_counter() - started) * 1000), attempt=attempt,
                 error=f"{type(exc).__name__}: {redact(str(exc))[:200]}")
            raise
        finally:
            current_workflow.reset(tok_w)
            current_node.reset(tok_n)

    run.__name__ = name
    return run


# ----------------------------------------------------------------------------- ingest nodes
GRANT_DOC = {"read_document"}


def _parse(state: dict) -> dict:
    doc = registry.call("parse_pdf", {"path": state["file_path"]}, GRANT_DOC)
    return {"document": doc}


def _security_scan(state: dict) -> dict:
    res = registry.call("scan_prompt_injection", {"pages": state["document"]["pages"]}, GRANT_DOC)
    warnings = []
    if res["findings"]:
        warnings.append(f"{len(res['findings'])} passage(s) in the document look like instructions to an AI system; they were treated as untrusted text only.")
        emit("warning", node="security_scan", message=warnings[0], kinds=sorted({f['kind'] for f in res["findings"]}))
    q = state["document"]["quality"]
    for issue in q["issues"]:
        warnings.append(issue)
    return {"injection_findings": res["findings"], "warnings": warnings}


# ------------------------------------------------------------------------- human review node
def human_review(state: dict) -> dict:
    """Pause the workflow. ``interrupt`` persists state in the checkpointer; the API resumes with a decision."""
    flagged = [c["id"] for c in state.get("clauses", []) if c.get("uncertain") or c["evidence"].get("status") == "fuzzy"]
    request = {
        "workflow_id": state["workflow_id"],
        "reasons": state.get("review_reasons", []),
        "flagged_clause_ids": flagged,
        "counts": {"clauses": len(state.get("clauses", [])), "risks": len(state.get("risks", [])), "negotiation": len(state.get("negotiation", []))},
    }
    raw = interrupt(request)  # first execution raises GraphInterrupt; on resume this returns the decision
    decision = ReviewDecision.model_validate(raw if isinstance(raw, dict) else {})
    out = apply_review(state, decision)
    emit("review_action", node="human_review", action=decision.submit_action, summary=out["review"]["summary"])
    out["needs_review"] = False
    return out


def fail_node(state: dict) -> dict:
    return {"status": "failed"}


NODE_FUNCS = {
    "cuad_model": run_cuad_model,
    "language_model": read_with_language_model,
    "classification": reconcile,
    "risk_scoring": score_risks,
    "risk": assess_risks,
    "protections": find_protections,
    "missing": analyze_missing,
    "conflicts": detect_conflicts,
    "retrieval": retrieve,
    "research": research_clauses,
    "evidence_check": check_evidence,
    "verification": verify,
    "negotiation": build_negotiation,
    "report": assemble_report,
    "quality_assurance": assure_quality,
}
_ = ReviewObjective
