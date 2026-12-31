"""Protections CUAD does not label: indemnity, confidentiality, payment, disputes, force majeure, data protection.

CUAD's 41 categories leave these out, so the CUAD model cannot find them. They are located by wording rules instead, and the
report says so. "Not found" means the wording was not recognised, which is a prompt to check, not proof of absence.
"""
from __future__ import annotations

import re

from core.events import emit
from cuad.segment import segments
from schemas.report import Protection

RULES: list[tuple[str, str, str]] = [
    ("Indemnification", "liability", r"\b(?:indemnif(?:y|ies|ied|ication)|hold(?:s)? (?:\w+ ){0,6}harmless)\b"),
    ("Confidentiality", "confidentiality", r"\b(?:confidential information|keep (?:\w+ ){0,4}confidential|non-?disclosure|shall not disclose)\b"),
    ("Payment terms", "financial", r"\b(?:invoices?|fees?|payments?|amounts?)\b[^.]{0,120}\b(?:due|payable|paid|pay)\b|\bshall pay\b|\bnet (?:\w+ )?\(?\d{2}\)?\b"),
    ("Dispute resolution", "dispute_resolution", r"\b(?:arbitrat(?:ion|or|ed)|mediation|exclusive jurisdiction|courts? of (?:competent|the)|dispute resolution)\b"),
    ("Termination for breach", "termination", r"\bterminat\w+\b[^.]{0,160}\b(?:material(?:ly)? breach|breach(?:es)?|default)\b"),
    ("Force majeure", "commercial", r"\b(?:force majeure|acts? of god|beyond (?:\w+ ){0,3}reasonable control)\b"),
    ("Data protection", "compliance", r"\b(?:personal data|personal information|data protection|gdpr|privacy laws?)\b"),
]
_RX = [(n, d, re.compile(rx, re.I)) for n, d, rx in RULES]


def find_protections(state: dict) -> dict:
    out: list[dict] = []
    for name, domain, rx in _RX:
        hit = None
        for p in state["document"]["pages"]:
            for s, e in segments(p["text"]):
                if e - s >= 40 and rx.search(p["text"], s, e):  # longer than a bare heading
                    hit = (p["page"], p["text"][s:e][:600])
                    break
            if hit:
                break
        out.append(Protection(name=name, domain=domain, found=bool(hit), page=hit[0] if hit else None, quote=hit[1] if hit else "",
                              note="" if hit else "No wording of this kind was recognised. Check the contract before relying on that.").model_dump())
    emit("note", node="protections", message=f"{sum(o['found'] for o in out)} of {len(out)} protections outside CUAD recognised by wording rules")
    return {"protections": out}
