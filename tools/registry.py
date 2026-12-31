"""Agent tool registry.

Each tool declares name, description, pydantic input/output schemas, the permissions it needs,
a timeout and a per-workflow call budget. Agents are granted a set of permissions; calling a
tool outside that set raises ``ToolPermissionError``. Every call (except hot-path tools marked
``quiet``) emits a ``tool_call`` event, so the Observatory shows real tool use.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from core.events import emit
from core.runtime import current_node, current_workflow


class ToolError(Exception): ...
class ToolPermissionError(ToolError): ...
class ToolLimitError(ToolError): ...
class ToolTimeout(ToolError): ...


@dataclass
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    fn: Callable[[BaseModel], Any]
    permissions: frozenset[str] = field(default_factory=frozenset)
    timeout_s: float = 60.0
    max_calls_per_run: int = 500
    quiet: bool = False  # hot-path tools: callers emit one summary event instead of one per call

    def describe(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "permissions": sorted(self.permissions),
            "timeout_s": self.timeout_s,
            "max_calls_per_run": self.max_calls_per_run,
            "input_schema": self.input_model.model_json_schema(),
            "output_schema": self.output_model.model_json_schema(),
        }


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}
        self._calls: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        self._lock = threading.Lock()

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"tool '{spec.name}' already registered")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        if name not in self._tools:
            raise ToolError(f"unknown tool '{name}'")
        return self._tools[name]

    def list(self) -> list[dict]:
        return [t.describe() for t in self._tools.values()]

    def available_to(self, granted: set[str] | frozenset[str]) -> list[dict]:
        """What an agent may choose from: only the tools its permissions cover."""
        return [t.describe() for t in self._tools.values() if t.permissions and t.permissions <= set(granted)]

    def as_langchain_tools(self, granted: set[str] | frozenset[str], names: list[str] | None = None) -> list:
        """The same tools for LangChain models that support tool calling. Permissions, limits and logging still apply."""
        from langchain_core.tools import StructuredTool

        def wrap(spec: ToolSpec) -> StructuredTool:
            return StructuredTool.from_function(func=lambda **kw: self.call(spec.name, kw, granted), name=spec.name, description=spec.description, args_schema=spec.input_model)

        return [wrap(t) for t in self._tools.values() if t.permissions <= set(granted) and (names is None or t.name in names)]

    def call(self, name: str, args: dict | BaseModel, granted: set[str] | frozenset[str]) -> dict:
        spec = self.get(name)
        missing = spec.permissions - set(granted)
        if missing:
            raise ToolPermissionError(f"tool '{name}' requires permission(s) {sorted(missing)}")
        wf = current_workflow.get() or "-"
        with self._lock:
            self._calls[wf][name] += 1
            n = self._calls[wf][name]
        if n > spec.max_calls_per_run:
            raise ToolLimitError(f"tool '{name}' exceeded {spec.max_calls_per_run} calls for this run")
        try:
            parsed = args if isinstance(args, BaseModel) else spec.input_model.model_validate(args)
        except ValidationError as exc:
            raise ToolError(f"invalid input for '{name}': {exc.errors()[0]['msg']}") from exc

        started = time.perf_counter()
        status, err = "ok", None
        try:
            if spec.timeout_s and spec.timeout_s > 0:
                with ThreadPoolExecutor(max_workers=1) as ex:
                    import contextvars

                    fut = ex.submit(contextvars.copy_context().run, spec.fn, parsed)
                    try:
                        raw = fut.result(timeout=spec.timeout_s)
                    except FutureTimeout as exc:
                        raise ToolTimeout(f"tool '{name}' exceeded {spec.timeout_s}s") from exc
            else:
                raw = spec.fn(parsed)
            out = spec.output_model.model_validate(raw if isinstance(raw, (dict, BaseModel)) else {"result": raw})
            return out.model_dump()
        except ToolError as exc:
            status, err = "error", str(exc)
            raise
        except Exception as exc:
            status, err = "error", f"{type(exc).__name__}: {str(exc)[:160]}"
            raise ToolError(err) from exc
        finally:
            if not spec.quiet or status != "ok":
                emit("tool_call", node=current_node.get(), tool=name, status=status, error=err,
                     duration_ms=int((time.perf_counter() - started) * 1000), call_no=n)

    def reset_counters(self, workflow_id: str) -> None:
        with self._lock:
            self._calls.pop(workflow_id, None)


registry = ToolRegistry()
