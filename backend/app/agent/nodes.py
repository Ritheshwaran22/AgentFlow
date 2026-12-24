import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from fastmcp.exceptions import ToolError
from langgraph.types import interrupt
from pydantic import BaseModel, ValidationError

from app.agent.intent import (
    DeterministicFallbackLLMClient,
    ExtractedIntent,
    IntentType,
    LLMClient,
    extract_intent_with_usage,
)
from app.agent.state import AgentState
from app.mcp.client import MCPToolClient
from app.policy.engine import PolicyEngine
from app.policy.rules import parse_utc_iso
from app.policy.types import (
    ActionType,
    CustomerSnapshot,
    OrderSnapshot,
    PolicyActor,
    PolicyContext,
    PolicyDecision,
    PolicyOutcome,
    ProposedAction,
    ReasonCode,
    SubscriptionSnapshot,
)


class ApprovalInput(BaseModel):
    """Structured human reviewer decision supplied via Command(resume=...)."""

    approved: bool
    reviewer: str | None = None
    notes: str | None = None
    approval_proof: str | None = None


@dataclass
class WorkflowDependencies:
    """Injected runtime dependencies for the LangGraph customer-operations workflow."""

    policy_engine: PolicyEngine
    mcp_client: MCPToolClient
    llm_client: LLMClient | None = None


def _build_proposed_actions(state: AgentState) -> list[ProposedAction]:
    intent = ExtractedIntent.model_validate(state["extracted_intent"])
    actor = PolicyActor.model_validate(state.get("actor") or {})
    customer_id = state["customer_id"]
    actions: list[ProposedAction] = []

    if intent.intent_type in (
        IntentType.REFUND,
        IntentType.COMBINED_REFUND_AND_CANCELLATION,
    ):
        actions.append(
            ProposedAction(
                action_type=ActionType.REFUND,
                customer_id=customer_id,
                order_number=intent.order_number,
                refund_amount=intent.refund_amount,
                currency=intent.currency,
                reason=intent.reason,
                actor=actor,
            )
        )

    if intent.intent_type in (
        IntentType.SUBSCRIPTION_CANCELLATION,
        IntentType.COMBINED_REFUND_AND_CANCELLATION,
    ):
        actions.append(
            ProposedAction(
                action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                customer_id=customer_id,
                subscription_number=intent.subscription_number,
                immediate=intent.immediate,
                reason=intent.reason,
                actor=actor,
            )
        )

    return actions


def _aggregate_decisions(decisions: list[PolicyDecision]) -> PolicyDecision:
    if len(decisions) == 1:
        return decisions[0]

    rejects = [d for d in decisions if d.outcome == PolicyOutcome.REJECT]
    approvals = [d for d in decisions if d.outcome == PolicyOutcome.REQUIRE_APPROVAL]

    if rejects:
        selected = rejects
        outcome = PolicyOutcome.REJECT
    elif approvals:
        selected = approvals
        outcome = PolicyOutcome.REQUIRE_APPROVAL
    else:
        selected = decisions
        outcome = PolicyOutcome.ALLOW

    codes: list[ReasonCode] = []
    for decision in selected:
        for code in decision.reason_codes:
            if code not in codes:
                codes.append(code)

    explanation = " | ".join(decision.explanation for decision in selected)
    return PolicyDecision(
        outcome=outcome,
        action_type=decisions[0].action_type,
        reason_codes=codes,
        explanation=explanation,
        evaluated_at=decisions[0].evaluated_at,
        requires_human_approval=(outcome == PolicyOutcome.REQUIRE_APPROVAL),
        metadata={"combined_action_count": len(decisions)},
    )


def _append_transition(
    state: AgentState, node: str, started: float, outcome: str
) -> list[dict[str, Any]]:
    history = list(state.get("node_transitions") or [])
    history.append(
        {
            "node": node,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            "outcome": outcome,
        }
    )
    return history


def _timed_mcp_call(
    mcp_client: MCPToolClient,
    calls_log: list[dict[str, Any]],
    *,
    tool_name: str,
    arguments: dict[str, Any],
    correlation_id: str | None,
) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        res = mcp_client.call_tool(tool_name, arguments)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        status = (
            "error"
            if res.get("error")
            else str(res.get("status") or ("ok" if res.get("found", True) else "not_found"))
        )
        calls_log.append(
            {
                "tool": tool_name,
                "status": status,
                "duration_ms": elapsed_ms,
                "correlation_id": correlation_id,
            }
        )
        return res
    except (ToolError, RuntimeError, ValueError) as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        calls_log.append(
            {
                "tool": tool_name,
                "status": f"exception:{type(exc).__name__}",
                "duration_ms": elapsed_ms,
                "correlation_id": correlation_id,
            }
        )
        raise


def make_nodes(deps: WorkflowDependencies) -> dict[str, Callable[[AgentState], dict[str, Any]]]:
    """Create the 6 LangGraph workflow nodes backed by controlled MCP tools."""

    def triage(state: AgentState) -> dict[str, Any]:
        started = time.perf_counter()
        active_llm = (
            DeterministicFallbackLLMClient()
            if state.get("force_deterministic")
            else deps.llm_client
        )
        intent, source, error, token_usage = extract_intent_with_usage(
            state["customer_request"], llm_client=active_llm
        )
        if intent is None:
            return {
                "extracted_intent": None,
                "intent_valid": False,
                "extraction_source": source,
                "triage_error": error or "Unable to validate customer intent.",
                "approval_status": "not_required",
                "token_usage": token_usage,
                "node_transitions": _append_transition(state, "triage", started, "invalid_intent"),
            }

        if not intent.can_handle_safely or intent.intent_type == IntentType.UNSUPPORTED:
            return {
                "extracted_intent": intent.model_dump(mode="json"),
                "intent_valid": False,
                "extraction_source": source,
                "triage_error": intent.safety_note
                or "Request cannot be handled safely by automated customer operations.",
                "approval_status": "not_required",
                "token_usage": token_usage,
                "node_transitions": _append_transition(state, "triage", started, "unsupported"),
            }

        return {
            "extracted_intent": intent.model_dump(mode="json"),
            "intent_valid": True,
            "extraction_source": source,
            "triage_error": None,
            "approval_status": "not_required",
            "token_usage": token_usage,
            "node_transitions": _append_transition(
                state, "triage", started, f"valid:{intent.intent_type.value}"
            ),
        }

    def fetch_context(state: AgentState) -> dict[str, Any]:
        started = time.perf_counter()
        intent = ExtractedIntent.model_validate(state["extracted_intent"])
        customer_id = state["customer_id"]
        cid = state.get("correlation_id")
        calls_log = list(state.get("mcp_tool_calls") or [])
        raw_eval_at = state.get("evaluated_at")
        now_utc = (
            parse_utc_iso(raw_eval_at)
            if raw_eval_at
            else datetime.now(timezone.utc)
        )

        try:
            history_res = _timed_mcp_call(
                deps.mcp_client,
                calls_log,
                tool_name="get_refund_history",
                arguments={
                    "customer_id": customer_id,
                    "lookback_days": deps.policy_engine.config.repeated_refund_lookback_days,
                },
                correlation_id=cid,
            )
            if history_res.get("error"):
                return {
                    "retrieved_context": None,
                    "context_error": str(history_res["error"]),
                    "mcp_tool_calls": calls_log,
                    "node_transitions": _append_transition(
                        state, "fetch_context", started, "history_error"
                    ),
                }

            customer_snapshot = (
                {"id": customer_id, "email": ""}
                if history_res.get("customer_exists")
                else None
            )

            order_snapshot: dict[str, Any] | None = None
            if intent.order_number:
                order_res = _timed_mcp_call(
                    deps.mcp_client,
                    calls_log,
                    tool_name="get_order_details",
                    arguments={"customer_id": customer_id, "order_number": intent.order_number},
                    correlation_id=cid,
                )
                if order_res.get("ownership_mismatch"):
                    order_snapshot = OrderSnapshot(
                        id="__restricted__",
                        order_number=intent.order_number,
                        customer_id="__other_customer__",
                        amount=Decimal(0),
                        currency="INR",
                        status="delivered",
                    ).model_dump(mode="json")
                elif order_res.get("error"):
                    return {
                        "retrieved_context": None,
                        "context_error": str(order_res["error"]),
                        "mcp_tool_calls": calls_log,
                        "node_transitions": _append_transition(
                            state, "fetch_context", started, "order_error"
                        ),
                    }
                elif order_res.get("found") and order_res.get("order"):
                    order_snapshot = order_res["order"]

            subscription_snapshot: dict[str, Any] | None = None
            if intent.subscription_number:
                sub_res = _timed_mcp_call(
                    deps.mcp_client,
                    calls_log,
                    tool_name="get_subscription_details",
                    arguments={
                        "customer_id": customer_id,
                        "subscription_number": intent.subscription_number,
                    },
                    correlation_id=cid,
                )
                if sub_res.get("ownership_mismatch"):
                    subscription_snapshot = SubscriptionSnapshot(
                        id="__restricted__",
                        subscription_number=intent.subscription_number,
                        customer_id="__other_customer__",
                        plan_name="restricted",
                        amount=Decimal(0),
                        currency="INR",
                        status="active",
                    ).model_dump(mode="json")
                elif sub_res.get("error"):
                    return {
                        "retrieved_context": None,
                        "context_error": str(sub_res["error"]),
                        "mcp_tool_calls": calls_log,
                        "node_transitions": _append_transition(
                            state, "fetch_context", started, "subscription_error"
                        ),
                    }
                elif sub_res.get("found") and sub_res.get("subscription"):
                    subscription_snapshot = sub_res["subscription"]

            prior_refund_timestamps = [
                item["created_at"]
                for item in history_res.get("refunds", [])
                if item.get("created_at")
            ]

            return {
                "retrieved_context": {
                    "customer": customer_snapshot,
                    "order": order_snapshot,
                    "subscription": subscription_snapshot,
                    "prior_refund_timestamps": prior_refund_timestamps,
                    "evaluated_at": now_utc.isoformat(),
                },
                "context_error": None,
                "mcp_tool_calls": calls_log,
                "node_transitions": _append_transition(state, "fetch_context", started, "ok"),
            }
        except (ToolError, RuntimeError, ValueError) as exc:
            return {
                "retrieved_context": None,
                "context_error": f"MCP context retrieval error: {exc}",
                "mcp_tool_calls": calls_log,
                "node_transitions": _append_transition(state, "fetch_context", started, "error"),
            }

    def evaluate_policy(state: AgentState) -> dict[str, Any]:
        started = time.perf_counter()
        ctx_raw = state["retrieved_context"] or {}
        context = PolicyContext(
            customer=(
                CustomerSnapshot.model_validate(ctx_raw["customer"])
                if ctx_raw.get("customer")
                else None
            ),
            order=(
                OrderSnapshot.model_validate(ctx_raw["order"])
                if ctx_raw.get("order")
                else None
            ),
            subscription=(
                SubscriptionSnapshot.model_validate(ctx_raw["subscription"])
                if ctx_raw.get("subscription")
                else None
            ),
            prior_refund_timestamps=[
                parse_utc_iso(ts)
                for ts in ctx_raw.get("prior_refund_timestamps", [])
            ],
            evaluated_at=(
                parse_utc_iso(ctx_raw["evaluated_at"])
                if ctx_raw.get("evaluated_at")
                else datetime.now(timezone.utc)
            ),
        )

        actions = _build_proposed_actions(state)
        decisions = [deps.policy_engine.evaluate(action, context) for action in actions]
        overall = _aggregate_decisions(decisions)

        approval_status = (
            "pending"
            if overall.outcome == PolicyOutcome.REQUIRE_APPROVAL
            else "not_required"
        )
        approval_events = list(state.get("approval_events") or [])
        if overall.outcome == PolicyOutcome.REQUIRE_APPROVAL:
            approval_events.append(
                {
                    "event": "approval_requested",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "reason_codes": [c.value for c in overall.reason_codes],
                }
            )
        return {
            "policy_decision": overall.model_dump(mode="json"),
            "policy_decisions": [d.model_dump(mode="json") for d in decisions],
            "approval_status": approval_status,
            "approval_proof": None,
            "approval_events": approval_events,
            "node_transitions": _append_transition(
                state, "evaluate_policy", started, overall.outcome.value
            ),
        }

    def human_approval(state: AgentState) -> dict[str, Any]:
        # No side effects here: LangGraph restarts interrupted nodes on Command(resume=...).
        resume_data = interrupt(
            {
                "thread_id": state["thread_id"],
                "customer_id": state["customer_id"],
                "extracted_intent": state.get("extracted_intent"),
                "policy_decision": state.get("policy_decision"),
                "policy_decisions": state.get("policy_decisions", []),
                "instructions": "Resume with {'approved': bool, 'reviewer': str | None, 'notes': str | None}",
            }
        )
        started = time.perf_counter()
        approval_events = list(state.get("approval_events") or [])

        try:
            if isinstance(resume_data, bool):
                approval = ApprovalInput(approved=resume_data)
            elif isinstance(resume_data, dict):
                approval = ApprovalInput.model_validate(resume_data)
            else:
                raise TypeError("Invalid approval payload type.")
        except (ValidationError, ValueError, TypeError) as exc:
            approval_events.append(
                {
                    "event": "approval_invalid_payload",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            return {
                "approval_status": "rejected",
                "approval_reviewer": None,
                "approval_notes": f"Invalid approval resume payload: {exc}",
                "approval_proof": None,
                "approval_events": approval_events,
                "node_transitions": _append_transition(
                    state, "human_approval", started, "invalid_payload"
                ),
            }

        status_label = "approved" if approval.approved else "rejected"
        approval_events.append(
            {
                "event": f"approval_{status_label}",
                "reviewer": approval.reviewer,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        return {
            "approval_status": status_label,
            "approval_reviewer": approval.reviewer,
            "approval_notes": approval.notes,
            "approval_proof": approval.approval_proof if approval.approved else None,
            "approval_events": approval_events,
            "node_transitions": _append_transition(
                state, "human_approval", started, status_label
            ),
        }

    def execute_action(state: AgentState) -> dict[str, Any]:
        started = time.perf_counter()
        cid = state.get("correlation_id")
        calls_log = list(state.get("mcp_tool_calls") or [])
        actions = _build_proposed_actions(state)
        decisions = [
            PolicyDecision.model_validate(d)
            for d in state.get("policy_decisions", [])
        ]
        if len(actions) != len(decisions):
            return {
                "execution_result": {
                    "overall_status": "failed",
                    "simulated": True,
                    "outcomes": [],
                    "error": "Mismatch between proposed actions and policy decisions.",
                },
                "mcp_tool_calls": calls_log,
                "node_transitions": _append_transition(state, "execute_action", started, "mismatch"),
            }

        outcomes: list[dict[str, Any]] = []
        approval_status = state.get("approval_status", "not_required")
        approval_reviewer = state.get("approval_reviewer")
        approval_proof = state.get("approval_proof")
        evaluated_at = state.get("evaluated_at")

        try:
            for action, decision in zip(actions, decisions, strict=True):
                if decision.outcome == PolicyOutcome.REJECT or (
                    decision.outcome == PolicyOutcome.REQUIRE_APPROVAL
                    and approval_status != "approved"
                ):
                    return {
                        "execution_result": {
                            "overall_status": "blocked",
                            "simulated": True,
                            "outcomes": outcomes,
                            "error": (
                                f"Execution refused: action '{action.action_type.value}' "
                                f"is not authorized ({decision.outcome.value}, {approval_status})."
                            ),
                        },
                        "mcp_tool_calls": calls_log,
                        "node_transitions": _append_transition(
                            state, "execute_action", started, "blocked"
                        ),
                    }

                if action.action_type == ActionType.REFUND:
                    tool_res = _timed_mcp_call(
                        deps.mcp_client,
                        calls_log,
                        tool_name="execute_refund",
                        arguments={
                            "thread_id": state["thread_id"],
                            "customer_id": action.customer_id,
                            "order_number": action.order_number,
                            "refund_amount": str(action.refund_amount),
                            "currency": action.currency,
                            "reason": action.reason,
                            "policy_decision": decision.model_dump(mode="json"),
                            "approval_status": approval_status,
                            "approval_reviewer": approval_reviewer,
                            "approval_proof": approval_proof,
                            "evaluated_at": evaluated_at,
                        },
                        correlation_id=cid,
                    )
                elif action.action_type == ActionType.SUBSCRIPTION_CANCELLATION:
                    tool_res = _timed_mcp_call(
                        deps.mcp_client,
                        calls_log,
                        tool_name="cancel_subscription",
                        arguments={
                            "thread_id": state["thread_id"],
                            "customer_id": action.customer_id,
                            "subscription_number": action.subscription_number,
                            "immediate": action.immediate,
                            "reason": action.reason,
                            "policy_decision": decision.model_dump(mode="json"),
                            "approval_status": approval_status,
                            "approval_reviewer": approval_reviewer,
                            "approval_proof": approval_proof,
                            "evaluated_at": evaluated_at,
                        },
                        correlation_id=cid,
                    )
                else:
                    tool_res = {
                        "action_type": action.action_type.value,
                        "target_identifier": "unknown",
                        "status": "failed",
                        "message": f"Unsupported action type: {action.action_type.value}",
                    }
                outcomes.append(tool_res)
        except (ToolError, RuntimeError, ValueError) as exc:
            return {
                "execution_result": {
                    "overall_status": "failed",
                    "simulated": True,
                    "outcomes": outcomes,
                    "error": f"MCP execution call failed: {exc}",
                },
                "mcp_tool_calls": calls_log,
                "node_transitions": _append_transition(state, "execute_action", started, "error"),
            }

        statuses = {item.get("status") for item in outcomes}
        if statuses == {"succeeded"}:
            overall = "succeeded"
        elif statuses == {"duplicate_blocked"}:
            overall = "duplicate_blocked"
        elif "failed" in statuses and "succeeded" in statuses:
            overall = "partial_failure"
        elif "failed" in statuses:
            overall = "failed"
        else:
            overall = "blocked"

        error_msgs = [
            str(item.get("message"))
            for item in outcomes
            if item.get("status") in ("failed", "blocked") and item.get("message")
        ]
        return {
            "execution_result": {
                "overall_status": overall,
                "simulated": True,
                "outcomes": outcomes,
                "error": "; ".join(error_msgs) if error_msgs else None,
            },
            "mcp_tool_calls": calls_log,
            "node_transitions": _append_transition(state, "execute_action", started, overall),
        }

    def respond(state: AgentState) -> dict[str, Any]:
        started = time.perf_counter()
        if not state.get("intent_valid"):
            error_detail = state.get("triage_error") or "Unsupported request."
            return {
                "final_response": (
                    f"Unable to process this request automatically: {error_detail}"
                ),
                "node_transitions": _append_transition(state, "respond", started, "invalid_intent"),
            }

        if state.get("context_error"):
            return {
                "final_response": (
                    "We could not retrieve your account records at this time "
                    f"({state['context_error']}). No operation was executed."
                ),
                "node_transitions": _append_transition(state, "respond", started, "context_error"),
            }

        decision = state.get("policy_decision") or {}
        outcome = decision.get("outcome")
        explanation = decision.get("explanation", "")

        if outcome == PolicyOutcome.REJECT.value:
            return {
                "final_response": (
                    f"Request rejected by policy: {explanation} No action was executed."
                ),
                "node_transitions": _append_transition(state, "respond", started, "policy_rejected"),
            }

        if (
            outcome == PolicyOutcome.REQUIRE_APPROVAL.value
            and state.get("approval_status") == "rejected"
        ):
            notes = state.get("approval_notes")
            suffix = f" Reviewer notes: {notes}." if notes else ""
            return {
                "final_response": (
                    "Request was declined during human approval review. "
                    f"No action was executed.{suffix}"
                ),
                "node_transitions": _append_transition(
                    state, "respond", started, "approval_rejected"
                ),
            }

        exec_result = state.get("execution_result")
        if exec_result is not None:
            status = exec_result.get("overall_status")
            outcomes = exec_result.get("outcomes", [])
            messages = [item.get("message", "") for item in outcomes if item.get("message")]
            if status == "succeeded":
                return {
                    "final_response": " ".join(messages)
                    or "Requested operation completed (simulated).",
                    "node_transitions": _append_transition(state, "respond", started, "succeeded"),
                }
            if status == "duplicate_blocked":
                return {
                    "final_response": " ".join(messages)
                    or "Duplicate operation blocked; action was already recorded.",
                    "node_transitions": _append_transition(
                        state, "respond", started, "duplicate_blocked"
                    ),
                }
            error = exec_result.get("error") or "Execution failed."
            return {
                "final_response": (
                    f"Operation could not be completed ({status}): {error}"
                ),
                "node_transitions": _append_transition(
                    state, "respond", started, f"execution_{status}"
                ),
            }

        return {
            "final_response": explanation or "Workflow finished without executing changes.",
            "node_transitions": _append_transition(state, "respond", started, "completed"),
        }

    return {
        "triage": triage,
        "fetch_context": fetch_context,
        "evaluate_policy": evaluate_policy,
        "human_approval": human_approval,
        "execute_action": execute_action,
        "respond": respond,
    }


def route_after_triage(state: AgentState) -> Literal["fetch_context", "respond"]:
    return "fetch_context" if state.get("intent_valid") else "respond"


def route_after_context(state: AgentState) -> Literal["evaluate_policy", "respond"]:
    return "respond" if state.get("context_error") else "evaluate_policy"


def route_after_policy(
    state: AgentState,
) -> Literal["execute_action", "human_approval", "respond"]:
    decision = state.get("policy_decision") or {}
    outcome = decision.get("outcome")
    if outcome == PolicyOutcome.ALLOW.value:
        return "execute_action"
    if outcome == PolicyOutcome.REQUIRE_APPROVAL.value:
        return "human_approval"
    return "respond"


def route_after_approval(state: AgentState) -> Literal["execute_action", "respond"]:
    return "execute_action" if state.get("approval_status") == "approved" else "respond"
