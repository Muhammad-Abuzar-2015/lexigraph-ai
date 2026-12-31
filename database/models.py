"""SQLAlchemy ORM models.

The three original tables (clause_types, clause_examples, analyzed_contracts) are kept
untouched so existing databases keep working; new tables are added alongside them.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- original tables
class ClauseType(Base):
    """The 41 CUAD clause types with descriptions and default risk categories."""

    __tablename__ = "clause_types"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=False)
    risk_category = Column(String(20), nullable=False)  # HIGH, MEDIUM, LOW

    examples = relationship("ClauseExample", back_populates="clause_type", cascade="all, delete-orphan")


class ClauseExample(Base):
    """CUAD-annotated example text spans for each clause type."""

    __tablename__ = "clause_examples"

    id = Column(Integer, primary_key=True, autoincrement=True)
    clause_type_id = Column(Integer, ForeignKey("clause_types.id"), nullable=False, index=True)
    source_contract = Column(String(500), nullable=False)
    text_span = Column(Text, nullable=False)

    clause_type = relationship("ClauseType", back_populates="examples")


class AnalyzedContract(Base):
    """Legacy (v1) analysis records. Read-only from the new code; still listed in Reports."""

    __tablename__ = "analyzed_contracts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    filename = Column(String(500), nullable=False)
    upload_date = Column(DateTime, default=_now)
    page_count = Column(Integer, default=0)
    overall_risk_score = Column(Float, default=0.0)
    parties = Column(Text, default="")
    report_json = Column(Text, default="{}")


# ------------------------------------------------------------------ new tables
class Batch(Base):
    __tablename__ = "batches"

    id = Column(String(36), primary_key=True)
    owner = Column(String(100), nullable=False, default="local", index=True)
    name = Column(String(200), default="")
    created_at = Column(DateTime, default=_now)


class Workflow(Base):
    """One contract review run. ``id`` doubles as the LangGraph checkpoint thread id."""

    __tablename__ = "workflows"

    id = Column(String(36), primary_key=True)
    owner = Column(String(100), nullable=False, default="local", index=True)
    batch_id = Column(String(36), ForeignKey("batches.id"), nullable=True, index=True)
    filename = Column(String(500), nullable=False)
    file_sha256 = Column(String(64), default="")
    stored_path = Column(String(1000), nullable=False)
    status = Column(String(30), nullable=False, default="queued", index=True)
    # queued | running | awaiting_review | completed | completed_with_warnings | failed | cancelled
    current_node = Column(String(80), default="")
    created_at = Column(DateTime, default=_now, index=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now)
    finished_at = Column(DateTime, nullable=True)
    page_count = Column(Integer, default=0)
    overall_risk_score = Column(Float, nullable=True)
    risk_band = Column(String(20), default="")
    contract_type = Column(String(100), default="")
    provider = Column(String(40), default="")
    model = Column(String(120), default="")
    is_mock = Column(Boolean, default=False)
    objective_json = Column(Text, default="{}")
    report_json = Column(Text, nullable=True)
    error = Column(Text, default="")
    usage_json = Column(Text, default="{}")
    attempt = Column(Integer, default=1)

    events = relationship("WorkflowEvent", back_populates="workflow", cascade="all, delete-orphan")


class WorkflowEvent(Base):
    """Append-only execution log written by the real graph nodes (never simulated)."""

    __tablename__ = "workflow_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    workflow_id = Column(String(36), ForeignKey("workflows.id"), nullable=False, index=True)
    ts = Column(DateTime, default=_now)
    type = Column(String(40), nullable=False)
    node = Column(String(80), default="")
    payload = Column(Text, default="{}")

    workflow = relationship("Workflow", back_populates="events")


Index("ix_events_wf_id", WorkflowEvent.workflow_id, WorkflowEvent.id)


class FeedbackEvent(Base):
    """Human reviewer decisions. Kept as an evaluation dataset; never used to retrain automatically."""

    __tablename__ = "feedback_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    workflow_id = Column(String(36), nullable=False, index=True)  # intentionally no FK: feedback outlives retention purges
    ts = Column(DateTime, default=_now)
    reviewer = Column(String(100), default="local")
    target_kind = Column(String(30), nullable=False)  # clause | risk | negotiation | missing | workflow
    target_id = Column(String(80), nullable=False)
    action = Column(String(30), nullable=False)  # approve | reject | edit | override | reanalyze
    original_json = Column(Text, default="{}")
    corrected_json = Column(Text, default="{}")
    note = Column(Text, default="")
    verified = Column(Boolean, default=False)  # set True only after a second human confirms


class AppSetting(Base):
    """User-adjustable workflow preferences (secrets are never stored here; they come from the environment)."""

    __tablename__ = "app_settings"

    key = Column(String(80), primary_key=True)
    value = Column(Text, nullable=False, default="")


class ReviewNote(Base):
    """A reviewer's note on a clause or a page. Notes never change a finding."""

    __tablename__ = "review_notes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    workflow_id = Column(String(36), ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False, index=True)
    clause_id = Column(String(40), nullable=True)
    page = Column(Integer, nullable=True)
    body = Column(Text, nullable=False)
    author = Column(String(100), nullable=False, default="local")
    created_at = Column(DateTime, default=_now)


class AuditEntry(Base):
    """Who did what, when. Rows are only ever added by the application."""

    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(DateTime, default=_now, index=True)
    actor = Column(String(100), nullable=False, index=True)
    action = Column(String(60), nullable=False)
    target = Column(String(80), default="", index=True)
    detail = Column(Text, default="{}")
