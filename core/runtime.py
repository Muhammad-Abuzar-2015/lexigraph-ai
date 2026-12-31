"""Per-run context (which workflow / node is executing) propagated via contextvars,
plus helpers to run work in threads without losing that context."""
from __future__ import annotations

import contextvars
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable, TypeVar

T = TypeVar("T")
R = TypeVar("R")

current_workflow: contextvars.ContextVar[str | None] = contextvars.ContextVar("current_workflow", default=None)
current_node: contextvars.ContextVar[str | None] = contextvars.ContextVar("current_node", default=None)


def parallel_map(fn: Callable[[T], R], items: Iterable[T], max_workers: int = 3) -> list[R]:
    """Run ``fn`` over ``items`` in a bounded thread pool, preserving order and context."""
    items = list(items)
    if not items:
        return []
    if max_workers <= 1 or len(items) == 1:
        return [fn(i) for i in items]
    with ThreadPoolExecutor(max_workers=min(max_workers, len(items))) as pool:
        futures = [pool.submit(contextvars.copy_context().run, fn, i) for i in items]
        return [f.result() for f in futures]
