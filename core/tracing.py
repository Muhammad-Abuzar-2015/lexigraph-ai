"""LangSmith is off unless it is switched on twice.

LangChain starts sending full prompts, contract text included, to LangSmith as soon as ``LANGSMITH_TRACING=true`` is set.
For contracts that has to be a deliberate choice, so ``ALLOW_LANGSMITH=true`` is required as well; otherwise the variable is
overruled at start-up. The built-in event log and the Operations screen need none of this.
"""
from __future__ import annotations

import os

_FLAGS = ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING_V2")


def _on(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def configure_tracing() -> bool:
    """Returns True when traces will be sent. Call once, before any model is used."""
    wanted = any(_on(f) for f in _FLAGS)
    if wanted and _on("ALLOW_LANGSMITH"):
        return True
    for f in _FLAGS:
        os.environ[f] = "false"
    return False


def tracing_destination() -> str | None:
    if not any(_on(f) for f in _FLAGS):
        return None
    return os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com").split("//")[-1].split("/")[0]
