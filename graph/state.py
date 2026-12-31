"""Typed LangGraph state.

``stage_done`` uses a custom reducer so parallel branches can each mark their stage complete
and the supervisor can reset stages (``{"__reset__": [...]}``) when a re-analysis loop starts.
"""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict, get_type_hints

from pydantic import BaseModel, Field


def merge_stage(old: dict | None, new: dict | None) -> dict:
    out = dict(old or {})
    for k, v in (new or {}).items():
        if k == "__reset__":
            for name in v:
                out.pop(name, None)
        else:
            out[k] = v
    return out


class ReviewObjective(BaseModel):
    """What the reviewer asked for. Validated at the API boundary and stored in state."""

    perspective: str = Field("neutral", description="neutral | customer | vendor (informational; rubric is perspective-neutral in v1)")
    focus_areas: list[str] = Field(default_factory=list)
    jurisdiction: str | None = None
    human_review: str = "on_flags"  # always | on_flags | never
    enable_research: bool = True
    enable_negotiation: bool = True
    max_verification_loops: int = 2
    max_review_loops: int = 1

    @classmethod
    def from_settings(cls, overrides: dict | None = None) -> "ReviewObjective":
        from core.settings import get_settings

        s = get_settings()
        base = {"human_review": s.human_review, "enable_research": s.enable_research, "enable_negotiation": s.enable_negotiation,
                "max_verification_loops": s.max_verification_loops}
        base.update({k: v for k, v in (overrides or {}).items() if v is not None})
        return cls.model_validate(base)


class ReviewState(TypedDict, total=False):
    # inputs
    workflow_id: str
    file_path: str
    filename: str
    objective: dict
    # supervisor
    plan: list[dict]
    next: Any  # str | list[str]
    stage_done: Annotated[dict, merge_stage]
    status: str
    retries: dict
    # document intelligence
    document: dict
    injection_findings: list[dict]
    # clause extraction: two readers, then one reconciled list
    model_findings: list[dict]
    llm_findings: list[dict]
    extractor: dict
    clauses: list[dict]
    rejected_findings: list[dict]
    chunk_failures: list[dict]
    contract_type: str
    # specialist outputs
    risk_scores: list[dict]
    risks: list[dict]
    protections: list[dict]
    missing: list[dict]
    completeness_score: float
    conflicts: list[dict]
    consistency_score: float
    retrieved: dict
    research: list[dict]
    negotiation: list[dict]
    # verification loop
    evidence_check: dict
    verification: dict
    verification_loops: int
    reanalyze_pages: list[int]
    # human review
    review_loops: int
    review: dict
    needs_review: bool
    review_reasons: list[str]
    # output
    report: dict
    quality: dict
    warnings: Annotated[list[str], operator.add]
    errors: Annotated[list[str], operator.add]


# ---- what each specialist subgraph may see and may change ------------------------------------------------
# A subgraph only receives the keys in its input schema and only hands back the keys in its output schema, so a
# specialist cannot overwrite another one's results, and accumulated warnings are not counted twice.
def _part(name: str, *keys: str) -> type:
    hints = get_type_hints(ReviewState, include_extras=True)
    return TypedDict(name, {k: hints[k] for k in keys}, total=False)  # type: ignore[operator]


_BASE = ("workflow_id", "objective", "stage_done", "document")
_OUT = ("stage_done", "warnings")
IngestIn = _part("IngestIn", "workflow_id", "objective", "stage_done", "file_path", "filename")
IngestOut = _part("IngestOut", *_OUT, "document", "injection_findings")
ExtractionIn = _part("ExtractionIn", *_BASE, "clauses", "rejected_findings", "reanalyze_pages")
ExtractionOut = _part("ExtractionOut", *_OUT, "clauses", "rejected_findings", "chunk_failures", "reanalyze_pages", "extractor")
RiskIn = _part("RiskIn", *_BASE, "clauses")
RiskOut = _part("RiskOut", *_OUT, "risks")
ResearchIn = _part("ResearchIn", *_BASE, "risks")
ResearchOut = _part("ResearchOut", *_OUT, "research")
AnalysisIn = _part("AnalysisIn", *_BASE, "clauses", "risks", "missing", "conflicts", "research")
AnalysisOut = _part("AnalysisOut", *_OUT, "risks", "protections", "missing", "contract_type", "completeness_score", "conflicts", "consistency_score", "research")
VerificationIn = _part("VerificationIn", *_BASE, "clauses", "risks", "missing", "conflicts", "research", "rejected_findings", "chunk_failures", "injection_findings", "verification_loops")
VerificationOut = _part("VerificationOut", *_OUT, "clauses", "risks", "missing", "conflicts", "research", "verification", "verification_loops", "reanalyze_pages", "rejected_findings")
ReportingIn = _part("ReportingIn", *ReviewState.__annotations__)
ReportingOut = _part("ReportingOut", *_OUT, "report", "quality")
