"""Structured JSON logging with redaction. Contract text is never logged on purpose;
the filter is a second line of defence for accidental leaks (emails, keys, long digit runs)."""
from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone

_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (re.compile(r"\b(gsk|sk|pk|ghp|xox[abp])[-_][A-Za-z0-9_\-]{16,}\b"), "[secret]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[number]"),
    (re.compile(r"(?i)(bearer|api[-_ ]?key)[\s:=]+\S+"), r"\1 [secret]"),
]
MAX_MESSAGE = 600


def redact(text: str) -> str:
    for pat, repl in _PATTERNS:
        text = pat.sub(repl, text)
    if len(text) > MAX_MESSAGE:
        text = text[:MAX_MESSAGE] + f"…[+{len(text) - MAX_MESSAGE} chars truncated]"
    return text


class _Redactor(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        return True


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in ("workflow_id", "node", "event"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if getattr(root, "_legallens_configured", False):
        root.setLevel(level)
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonFormatter())
    handler.addFilter(_Redactor())
    root.handlers = [handler]
    root.setLevel(level)
    root._legallens_configured = True  # type: ignore[attr-defined]
    for noisy in ("httpx", "httpcore", "urllib3", "pypdf"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
