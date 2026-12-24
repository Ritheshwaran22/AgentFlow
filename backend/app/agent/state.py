from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    """Typed LangGraph state persisted across durable checkpoints."""

    thread_id: str
    customer_id: str
    customer_request: str
    actor: dict[str, Any]
    evaluated_at: str | None
    force_deterministic: bool

    extracted_intent: dict[str, Any] | None
    intent_valid: bool
    extraction_source: str
    triage_error: str | None

    retrieved_context: dict[str, Any] | None
    context_error: str | None

    policy_decision: dict[str, Any] | None
    policy_decisions: list[dict[str, Any]]

    approval_status: str
    approval_reviewer: str | None
    approval_notes: str | None
    approval_proof: str | None

    execution_result: dict[str, Any] | None
    final_response: str

    correlation_id: str | None
    node_transitions: list[dict[str, Any]]
    mcp_tool_calls: list[dict[str, Any]]
    approval_events: list[dict[str, Any]]
    token_usage: dict[str, int] | None
