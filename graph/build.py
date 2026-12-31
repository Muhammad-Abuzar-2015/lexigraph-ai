"""Graph construction: a supervisor graph over specialist subgraphs.

ingest      document_intelligence -> security_scan
extraction  cuad_model || language_model -> classification
analysis    risk_assessment || missing || conflicts || protections, then legal_research
              risk_assessment  risk_scoring -> risk
              legal_research   retrieval -> research
verify      evidence_check -> verification
reporting   report -> quality_assurance
"""
from __future__ import annotations

import sqlite3
from functools import lru_cache

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from core.llm import StructuredOutputError, TransientLLMError
from core.settings import get_settings
from graph.nodes import NODE_FUNCS, NodeTimeout, _parse, _security_scan, fail_node, human_review, instrumented
from graph import state as st
from graph.state import ReviewState
from graph.supervisor import supervisor

RETRY = RetryPolicy(max_attempts=3, initial_interval=1.0, backoff_factor=2.0, max_interval=10.0,
                    retry_on=lambda e: isinstance(e, (TransientLLMError, StructuredOutputError, NodeTimeout)))


def _node(name: str, stage: str | None, **kw):
    return instrumented(name, stage, NODE_FUNCS[name], **kw)


def _ingest_subgraph():
    g = StateGraph(ReviewState, input_schema=st.IngestIn, output_schema=st.IngestOut)
    g.add_node("document_intelligence", instrumented("document_intelligence", "document_intelligence", _parse, timeout=600))
    g.add_node("security_scan", instrumented("security_scan", "security_scan", _security_scan))
    g.add_edge(START, "document_intelligence")
    g.add_edge("document_intelligence", "security_scan")
    g.add_edge("security_scan", END)
    return g.compile()


def _extraction_subgraph():
    """The CUAD model and the language model read the contract at the same time and do not see each other's work."""
    g = StateGraph(ReviewState, input_schema=st.ExtractionIn, output_schema=st.ExtractionOut)
    g.add_node("cuad_model", _node("cuad_model", None, timeout=900))
    g.add_node("language_model", _node("language_model", None), retry_policy=RETRY)
    g.add_node("classification", _node("classification", "classification"))
    g.add_edge(START, "cuad_model")
    g.add_edge(START, "language_model")
    g.add_edge(["cuad_model", "language_model"], "classification")
    g.add_edge("classification", END)
    return g.compile()


def _risk_subgraph():
    g = StateGraph(ReviewState, input_schema=st.RiskIn, output_schema=st.RiskOut)
    g.add_node("risk_scoring", _node("risk_scoring", None))
    g.add_node("risk", _node("risk", "risk"), retry_policy=RETRY)
    g.add_conditional_edges(START, _unless_done("risk", "risk_scoring"), ["risk_scoring", END])
    g.add_edge("risk_scoring", "risk")
    g.add_edge("risk", END)
    return g.compile()


def _research_subgraph():
    g = StateGraph(ReviewState, input_schema=st.ResearchIn, output_schema=st.ResearchOut)
    g.add_node("retrieval", _node("retrieval", None), retry_policy=RETRY)
    g.add_node("research", _node("research", "research"), retry_policy=RETRY)
    g.add_conditional_edges(START, _research_wanted, ["retrieval", END])
    g.add_edge("retrieval", "research")
    g.add_edge("research", END)
    return g.compile()


def _unless_done(stage: str, first: str):
    return lambda state: END if stage in (state.get("stage_done") or {}) else first


def _research_wanted(state: dict) -> str:
    wanted = (state.get("objective") or {}).get("enable_research", True)
    return END if not wanted or "research" in (state.get("stage_done") or {}) else "retrieval"


def _analysis_subgraph():
    """Risk, missing clauses, contradictions and other protections are independent, so they run in parallel; research needs the risks."""
    g = StateGraph(ReviewState, input_schema=st.AnalysisIn, output_schema=st.AnalysisOut)
    g.add_node("risk_assessment", _risk_subgraph())
    g.add_node("legal_research", _research_subgraph())
    for name in ("missing", "conflicts"):
        g.add_node(name, _node(name, name, skip_if_done=True), retry_policy=RETRY)
    g.add_node("protections", _node("protections", None))
    for first in ("risk_assessment", "missing", "conflicts", "protections"):
        g.add_edge(START, first)
    g.add_edge("risk_assessment", "legal_research")
    g.add_edge(["legal_research", "missing", "conflicts", "protections"], END)
    return g.compile()


def _verification_subgraph():
    g = StateGraph(ReviewState, input_schema=st.VerificationIn, output_schema=st.VerificationOut)
    g.add_node("evidence_check", _node("evidence_check", None))
    g.add_node("verification", _node("verification", "verification"))
    g.add_edge(START, "evidence_check")
    g.add_edge("evidence_check", "verification")
    g.add_edge("verification", END)
    return g.compile()


def _reporting_subgraph():
    g = StateGraph(ReviewState, input_schema=st.ReportingIn, output_schema=st.ReportingOut)
    g.add_node("report", _node("report", "report"))
    g.add_node("quality_assurance", _node("quality_assurance", None))
    g.add_edge(START, "report")
    g.add_edge("report", "quality_assurance")
    g.add_edge("quality_assurance", END)
    return g.compile()


def _route(state: dict):
    return state["next"]


def build_graph(checkpointer=None):
    g = StateGraph(ReviewState)
    g.add_node("supervisor", supervisor)
    g.add_node("ingest", _ingest_subgraph())
    g.add_node("extraction", _extraction_subgraph())
    g.add_node("analysis", _analysis_subgraph())
    g.add_node("verify", _verification_subgraph())
    g.add_node("negotiation", _node("negotiation", "negotiation"), retry_policy=RETRY)
    g.add_node("human_review", _human_review_node())
    g.add_node("reporting", _reporting_subgraph())
    g.add_node("fail", fail_node)

    g.add_edge(START, "supervisor")
    targets = ["ingest", "extraction", "analysis", "verify", "negotiation", "human_review", "reporting", "fail"]
    g.add_conditional_edges("supervisor", _route, {**{t: t for t in targets}, "END": END})
    for t in ["ingest", "extraction", "analysis", "verify", "negotiation", "human_review", "reporting"]:
        g.add_edge(t, "supervisor")
    g.add_edge("fail", END)
    return g.compile(checkpointer=checkpointer)


def _human_review_node():
    # interrupt() must run inside the graph's own execution context, so no thread wrapper here.
    from core.runtime import current_node, current_workflow

    def node(state: dict) -> dict:
        tw, tn = current_workflow.set(state["workflow_id"]), current_node.set("human_review")
        try:
            out = human_review(state)
            out["stage_done"] = {"human_review": {"ok": True}}
            return out
        finally:
            current_workflow.reset(tw)
            current_node.reset(tn)

    return node


@lru_cache(maxsize=1)
def get_checkpointer() -> SqliteSaver:
    s = get_settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(s.checkpoint_path), check_same_thread=False, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    saver = SqliteSaver(conn)
    saver.setup()
    return saver


_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph(get_checkpointer())
    return _graph


def reset_graph() -> None:
    global _graph
    _graph = None
    get_checkpointer.cache_clear()
