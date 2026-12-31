"""Offline, rule-based stand-in for an LLM.

It exists so the whole graph (routing, verification, checkpoints, UI) can be exercised and
tested without an API key or network. It is deterministic, only ever quotes text that is in
its input, and is clearly labelled as "mock" in run metadata, the UI and PDF reports.
Quality numbers measured with it say nothing about a real model.
"""
from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from agents.cuad import CLAUSE_CUES

_COMPILED = {t: [re.compile(p, re.I) for p in pats] for t, pats in CLAUSE_CUES.items()}
_PAGE = re.compile(r"^--- PAGE (\d+) ---$", re.M)
_SENT = re.compile(r"(?<!Corp\.)(?<!Inc\.)(?<!Ltd\.)(?<!Co\.)(?<!No\.)(?<=[.;:])\s+(?=[A-Z(\"“0-9])|\n+")

_CONTRACT_KEYWORDS = {
    "NDA / Confidentiality Agreement": ["confidential information", "non-disclosure", "nda"],
    "Employment Agreement": ["employee", "employment", "salary", "employer"],
    "Software / SaaS Agreement": ["software", "saas", "subscription", "hosted", "api"],
    "License Agreement": ["licensor", "licensee", "licensed"],
    "Distribution / Supply Agreement": ["distributor", "supplier", "territory", "products"],
    "Joint Venture / Partnership Agreement": ["joint venture", "partnership", "partners"],
    "Merger / Acquisition Agreement": ["merger", "acquisition", "purchase price", "closing"],
    "Service Agreement": ["services", "service provider", "statement of work", "maintenance", "support"],
    "Endorsement / Sponsorship Agreement": ["endorse", "sponsor"],
    "Research / Development Agreement": ["research", "development agreement", "deliverables"],
    "Lease / Real Estate Agreement": ["lease", "tenant", "landlord", "premises"],
    "Franchise Agreement": ["franchis"],
}

_SUGGESTIONS = {
    "Cap On Liability": "Each party's aggregate liability under this Agreement shall not exceed the fees paid or payable in the twelve (12) months preceding the claim, except for liability that cannot be limited by law.",
    "Governing Law": "This Agreement shall be governed by and construed in accordance with the laws of [JURISDICTION], without regard to its conflict-of-laws rules.",
    "Termination For Convenience": "Either party may terminate this Agreement for convenience on [60] days' prior written notice to the other party.",
    "Insurance": "Each party shall maintain commercially reasonable insurance coverage appropriate to its obligations under this Agreement and provide certificates on request.",
    "Anti-Assignment": "Neither party may assign this Agreement without the other party's prior written consent, not to be unreasonably withheld.",
    "Audit Rights": "Upon [30] days' notice and no more than once per year, a party may audit the other's relevant records to verify compliance with this Agreement.",
    "Warranty Duration": "Each warranty in this Agreement shall remain in effect for [twelve (12)] months from delivery or acceptance.",
}


def _payload(messages: list[BaseMessage]) -> Any:
    user = messages[-1].content
    m = re.search(r"<payload>\s*(.*?)\s*</payload>", str(user), re.S)
    return json.loads(m.group(1)) if m else {}


def _task(messages: list[BaseMessage]) -> str:
    m = re.match(r"TASK:\s*(\w+)", str(messages[0].content))
    return m.group(1) if m else "unknown"


def _classify(user: str) -> list[dict]:
    body = re.search(r"<contract_text>\n(.*?)\n</contract_text>", user, re.S)
    text = body.group(1) if body else user
    parts = _PAGE.split(text)
    out: list[dict] = []
    # parts = [pre, page_no, page_text, page_no, page_text ...]
    for i in range(1, len(parts) - 1, 2):
        page = int(parts[i])
        for sent in _SENT.split(parts[i + 1]):
            sent = sent.strip()
            if len(sent) < 25:
                continue
            labels = [t for t, pats in _COMPILED.items() if any(p.search(sent) for p in pats)]
            # a sentence that is only a bare heading carries no clause
            if not labels:
                continue
            hits = sum(1 for t in labels for p in _COMPILED[t] if p.search(sent))
            out.append({
                "clause_types": labels[:3],
                "quote": sent,
                "page": page,
                "section": "",
                "confidence": round(min(0.9, 0.55 + 0.1 * hits), 2),
            })
    return out


def _risk(payload: list[dict]) -> list[dict]:
    res = []
    for c in payload:
        facts = "; ".join(f["detail"] for f in c.get("factors", [])) or "no aggravating or mitigating wording was detected"
        res.append({
            "clause_id": c["clause_id"],
            "reasoning": f"{c['clause_type']} is rated {c['severity']} ({c['severity_score']}/10) under the scoring rubric: {facts}.",
            "recommended_action": "",  # empty: the agent falls back to the rubric's documented action for this domain
        })
    return res


def _missing(payload: dict) -> list[dict]:
    res = []
    for ct in payload.get("clause_types", []):
        res.append({
            "clause_type": ct,
            "importance": f"{ct} is normally expected in a {payload.get('contract_type', 'commercial')} and sets out the parties' agreed position.",
            "legal_risks": f"With no {ct} provision the parties may fall back on default legal rules, which can be uncertain or unfavourable.",
            "suggested_clause": _SUGGESTIONS.get(ct, f"[Suggested {ct} provision to be drafted by counsel for this transaction.]"),
        })
    return res


def _conflict(payload: dict) -> list[dict]:
    """Judging whether two different rules contradict needs a real model. The deterministic rules in
    agents/conflict_agent.py already run before this, so the stand-in adds nothing rather than guess."""
    return []


def _negotiation(payload: list[dict]) -> list[dict]:
    res = []
    for c in payload:
        sev = c.get("severity", "medium")
        res.append({
            "clause_id": c["clause_id"],
            "concern": f"The {c['clause_type']} provision may expose the reviewing party to risk ({sev}). {c.get('reasoning', '')}".strip(),
            "consequences": "If left unchanged, the clause may be enforced as written and limit remedies or increase exposure.",
            "priority": "must_have" if sev in {"high", "critical"} else "important",
            "alternative_wording": _SUGGESTIONS.get(c["clause_type"], f"[Counsel to propose balanced wording for the {c['clause_type']} clause.]"),
            "trade_offs": "A more balanced position may require concessions elsewhere, such as price or term length.",
            "fallback_position": "Accept the clause with a reasonable cap, mutuality and a notice-and-cure period.",
            "questions_for_counterparty": [f"What is the commercial rationale for the {c['clause_type']} wording?", "Would you accept a mutual version of this clause?"],
        })
    return res


def _research(payload: dict) -> dict:
    chunks = payload.get("chunks", [])
    if not chunks:
        return {"summary": "No retrieved source material was available for this clause.", "cited_chunk_ids": []}
    ids = [c["chunk_id"] for c in chunks[:3]]
    return {"summary": f"{len(chunks)} similar annotated clause(s) were retrieved from the configured sources; they show how comparable provisions are typically worded. See citations.", "cited_chunk_ids": ids}


def _plan_research(payload: dict) -> list[dict]:
    tools = ["search_knowledge", *(["lookup_legal_source"] if payload.get("jurisdiction_sources") else [])]
    return [{"clause_id": c["clause_id"], "tool": t, "reason": "standard research step"} for c in payload.get("clauses", []) for t in tools]


def _contract_type(payload: dict) -> dict:
    text = payload.get("excerpt", "").lower()
    best, score = "Service Agreement", 0
    for name, kws in _CONTRACT_KEYWORDS.items():
        s = sum(text.count(k) for k in kws)
        if s > score:
            best, score = name, s
    return {"contract_type": best}


class MockChatModel(BaseChatModel):
    """LangChain-compatible fake that routes by the ``TASK:`` header of the system prompt."""

    @property
    def _llm_type(self) -> str:
        return "legallens-heuristic-mock"

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        task = _task(messages)
        user = str(messages[-1].content)
        if task == "classify":
            result: Any = _classify(user)
        elif task == "risk_narrative":
            result = _risk(_payload(messages))
        elif task == "missing":
            result = _missing(_payload(messages))
        elif task == "conflict":
            result = _conflict(_payload(messages))
        elif task == "negotiation":
            result = _negotiation(_payload(messages))
        elif task == "research_summary":
            result = _research(_payload(messages))
        elif task == "plan_research":
            result = _plan_research(_payload(messages))
        elif task == "contract_type":
            result = _contract_type(_payload(messages))
        else:
            result = []
        content = json.dumps(result, ensure_ascii=False)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])
