from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.policy.types import PolicyActor


class AgentRequestCreate(BaseModel):
    """Input payload to start a stateful AgentCore customer-operations workflow."""

    customer_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=2000)
    thread_id: str | None = Field(default=None, min_length=1, max_length=100)
    actor: PolicyActor = Field(default_factory=PolicyActor)


class AgentApprovalResume(BaseModel):
    """Human reviewer decision used to resume an interrupted LangGraph thread."""

    approved: bool
    reviewer: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=500)


class AgentRunResponse(BaseModel):
    """Structured workflow state returned on run, interrupt, resume, or status lookup."""

    thread_id: str
    status: Literal["awaiting_approval", "completed"]
    customer_id: str
    customer_request: str | None = None
    extracted_intent: dict[str, Any] | None = None
    intent_valid: bool = False
    extraction_source: str | None = None
    retrieved_context: dict[str, Any] | None = None
    policy_decision: dict[str, Any] | None = None
    policy_decisions: list[dict[str, Any]] = Field(default_factory=list)
    approval_status: str = "not_required"
    approval_reviewer: str | None = None
    approval_notes: str | None = None
    interrupt_payload: dict[str, Any] | None = None
    execution_result: dict[str, Any] | None = None
    final_response: str | None = None
    correlation_id: str | None = None


class WorkflowTraceRead(BaseModel):
    """Structured workflow trace exposed to authenticated reviewers."""

    id: str
    correlation_id: str
    thread_id: str
    customer_id: str
    node_transitions: list[dict[str, Any]] = Field(default_factory=list)
    policy_outcome: str | None = None
    mcp_tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    approval_events: list[dict[str, Any]] = Field(default_factory=list)
    execution_status: str | None = None
    total_latency_ms: float | None = None
    failure_info: str | None = None
    token_usage: dict[str, Any] | None = None
    attempt_count: int
    created_at: datetime


class EvaluationReportResponse(BaseModel):
    """Evaluation report envelope for reviewer inspection."""

    available: bool
    report: dict[str, Any] | None = None


class ReviewerIdentityRead(BaseModel):
    """Server-verified reviewer principal returned by /agent/reviewer/me."""

    reviewer_id: str
    role: Literal["reviewer", "admin"]


class ExecutionAuditRead(BaseModel):
    """Read-only execution and idempotency audit record."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    thread_id: str
    idempotency_key: str
    operation_key: str | None = None
    customer_id: str
    action_type: str
    target_identifier: str
    amount: Decimal | None = None
    currency: str | None = None
    status: str
    simulated: bool
    message: str
    created_at: datetime
