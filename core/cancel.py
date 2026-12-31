"""Stop a running review. The request is noticed between steps and between model calls, never in the middle of a database write."""
from __future__ import annotations

import threading

from core.runtime import current_workflow

_requested: set[str] = set()
_lock = threading.Lock()


class WorkflowCancelled(Exception):
    """Raised inside a run whose owner asked for it to stop. Not retryable."""


def request(workflow_id: str) -> None:
    with _lock:
        _requested.add(workflow_id)


def clear(workflow_id: str) -> None:
    with _lock:
        _requested.discard(workflow_id)


def requested(workflow_id: str | None) -> bool:
    return workflow_id in _requested


def check(workflow_id: str | None = None) -> None:
    wid = workflow_id or current_workflow.get()
    if requested(wid):
        raise WorkflowCancelled("The review was cancelled.")
