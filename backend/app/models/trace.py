from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class WorkflowTrace(Base):
    """Persisted structured execution trace and indexed workflow summary per thread."""

    __tablename__ = "workflow_traces"
    __table_args__ = (
        Index(
            "ix_workflow_traces_status_updated",
            "workflow_status",
            "updated_at",
        ),
        Index(
            "ix_workflow_traces_customer_status_updated",
            "customer_id",
            "workflow_status",
            "updated_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    correlation_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    thread_id: Mapped[str] = mapped_column(
        String(100), unique=True, index=True, nullable=False
    )
    customer_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    workflow_status: Mapped[str] = mapped_column(
        String(32), default="completed", nullable=False
    )
    customer_request: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_intent_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    intent_valid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    extraction_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    policy_decision_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    policy_decisions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    approval_status: Mapped[str] = mapped_column(
        String(32), default="not_required", nullable=False
    )
    approval_reviewer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approval_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    node_transitions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    policy_outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mcp_tool_calls_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    approval_events_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    execution_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    total_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    failure_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_usage_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
