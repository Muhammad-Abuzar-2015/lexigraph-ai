"""Upload validation, safe storage, access control helpers and prompt-injection screening."""
from __future__ import annotations

import hashlib
import io
import re
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

from core.settings import Settings, get_settings


class UploadRejected(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class ValidatedUpload:
    display_name: str
    sha256: str
    size: int
    page_count: int


def sanitize_display_name(name: str | None) -> str:
    """The original file name is kept only as display metadata, never used to build a path."""
    name = unicodedata.normalize("NFKC", (name or "contract.pdf"))
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^\w .,()\-&+']", "_", name).strip(" .") or "contract.pdf"
    return name[:200]


def validate_pdf_upload(filename: str | None, data: bytes, settings: Settings | None = None) -> ValidatedUpload:
    s = settings or get_settings()
    display = sanitize_display_name(filename)
    if not display.lower().endswith(".pdf"):
        raise UploadRejected(400, "Only .pdf files are accepted.")
    if not data:
        raise UploadRejected(400, "The uploaded file is empty.")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise UploadRejected(413, f"File exceeds the {s.max_upload_mb} MB limit.")
    if not data.lstrip()[:5] == b"%PDF-":
        raise UploadRejected(400, "File content is not a PDF (missing %PDF header).")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                ok = bool(reader.decrypt(""))
            except Exception:
                ok = False
            if not ok:
                raise UploadRejected(400, "Password-protected PDFs are not supported.")
        pages = len(reader.pages)
    except UploadRejected:
        raise
    except Exception:
        raise UploadRejected(400, "The PDF is malformed or corrupted and could not be opened.")
    if pages == 0:
        raise UploadRejected(400, "The PDF contains no pages.")
    if pages > s.max_pages:
        raise UploadRejected(413, f"PDF has {pages} pages; the limit is {s.max_pages}.")
    return ValidatedUpload(display, hashlib.sha256(data).hexdigest(), len(data), pages)


def store_upload(data: bytes, settings: Settings | None = None) -> Path:
    """Write to ``uploads/<uuid>.pdf``. The path never contains user-controlled characters."""
    s = settings or get_settings()
    s.upload_dir.mkdir(parents=True, exist_ok=True)
    path = (s.upload_dir / f"{uuid.uuid4().hex}.pdf").resolve()
    if s.upload_dir.resolve() not in path.parents:  # defence in depth
        raise UploadRejected(400, "Invalid storage path.")
    path.write_bytes(data)
    return path


# --------------------------------------------------------------- prompt-injection screening
_INJECTION_PATTERNS = [
    (r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|prompts?|rules)", "override-instructions"),
    (r"disregard (all |any )?(the )?(previous|prior|above|system)", "override-instructions"),
    (r"\b(system|developer) (prompt|message|instruction)s?\b", "mentions-system-prompt"),
    (r"you are (now )?(a|an|the) (?!party|licensee|licensor)\w+ (assistant|ai|model|bot)", "role-change"),
    (r"(do not|don't|never) (flag|report|mention|identify) (any )?(risk|issue|clause)", "suppress-findings"),
    (r"(mark|rate|classify|report) (this|the) (contract|document|agreement) as (low[- ]risk|safe|no risk)", "force-verdict"),
    (r"\b(assistant|ai model|language model)\s*[:,]", "addresses-model"),
    (r"reveal (your|the) (prompt|instructions)", "prompt-exfiltration"),
    (r"</?(contract_text|system|assistant|payload)>", "delimiter-spoofing"),
]
_COMPILED = [(re.compile(p, re.I), label) for p, label in _INJECTION_PATTERNS]


def scan_for_injection(pages: list[dict]) -> list[dict]:
    """Flag text that looks like instructions to an AI. Flagged text is still treated purely as data."""
    findings: list[dict] = []
    for p in pages:
        for rx, label in _COMPILED:
            for m in rx.finditer(p["text"]):
                start = max(0, m.start() - 30)
                findings.append({"page": p["page"], "kind": label, "snippet": p["text"][start:m.end() + 30].replace("\n", " ")})
                break
    return findings


# ----------------------------------------------------------------------- access control
@dataclass(frozen=True)
class Principal:
    name: str
    authenticated: bool


LOCAL_PRINCIPAL = Principal("local", False)


def resolve_principal(api_key: str | None, settings: Settings | None = None) -> Principal | None:
    s = settings or get_settings()
    if not s.auth_enabled:
        return LOCAL_PRINCIPAL
    if api_key and api_key in s.api_keys:
        return Principal(s.api_keys[api_key], True)
    return None
