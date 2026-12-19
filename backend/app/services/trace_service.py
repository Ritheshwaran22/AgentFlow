from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.trace import WorkflowTrace
from app.schemas.agent import AgentRunResponse

logger = get_logger("agentcore.trace")


def _json_loads_or(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except ValueError:
        return fallback


class TraceService:
    """Persists and queries structured LangGraph workflow execution traces and summaries."""

    @staticmethod
    def record_trace(
        db: Session,
        *,
        correlation_id: str,
        thread_id: str,
        customer_id: str,
        node_transitions: list[dict[str, Any]],
        policy_outcome: str | None,
        mcp_tool_calls: list[dict[str, Any]],
        approval_events: list[dict[str, Any]],
        execution_status: str | None,
        total_latency_ms: float | None,
        failure_info: str | None,
        token_usage: dict[str, Any] | None,
        workflow_status: str = "completed",
        customer_request: str | None = None,
        extracted_intent: dict[str, Any] | None = None,
        intent_valid: bool = False,
        extraction_source: str | None = None,
        policy_decision: dict[str, Any] | None = None,
        policy_decisions: list[dict[str, Any]] | None = None,
        approval_status: str = "not_required",
        approval_reviewer: str | None = None,
        approval_notes: str | None = None,
        execution_result: dict[str, Any] | None = None,
        final_response: str | None = None,
    ) -> WorkflowTrace | None:
        now = datetime.now(timezone.utc)
        values: dict[str, Any] = {
            "id": str(uuid4()),
            "correlation_id": correlation_id,
            "thread_id": thread_id,
            "customer_id": customer_id,
            "workflow_status": workflow_status,
            "customer_request": customer_request,
            "extracted_intent_json": (
                json.dumps(extracted_intent) if extracted_intent is not None else None
            ),
            "intent_valid": bool(intent_valid),
            "extraction_source": extraction_source,
            "policy_decision_json": (
                json.dumps(policy_decision) if policy_decision is not None else None
            ),
            "policy_decisions_json": json.dumps(policy_decisions or []),
            "approval_status": approval_status,
            "approval_reviewer": approval_reviewer,
            "approval_notes": approval_notes,
            "execution_result_json": (
                json.dumps(execution_result) if execution_result is not None else None
            ),
            "final_response": final_response,
            "node_transitions_json": json.dumps(node_transitions),
            "policy_outcome": policy_outcome,
            "mcp_tool_calls_json": json.dumps(mcp_tool_calls),
            "approval_events_json": json.dumps(approval_events),
            "execution_status": execution_status,
            "total_latency_ms": total_latency_ms,
            "failure_info": failure_info,
            "token_usage_json": json.dumps(token_usage) if token_usage else None,
            "attempt_count": 1,
            "created_at": now,
            "updated_at": now,
        }

        update_set: dict[str, Any] = {
            "correlation_id": values["correlation_id"],
            "workflow_status": values["workflow_status"],
            "customer_request": values["customer_request"],
            "extracted_intent_json": values["extracted_intent_json"],
            "intent_valid": values["intent_valid"],
            "extraction_source": values["extraction_source"],
            "policy_decision_json": values["policy_decision_json"],
            "policy_decisions_json": values["policy_decisions_json"],
            "approval_status": values["approval_status"],
            "approval_reviewer": values["approval_reviewer"],
            "approval_notes": values["approval_notes"],
            "execution_result_json": values["execution_result_json"],
            "final_response": values["final_response"],
            "policy_outcome": values["policy_outcome"],
            "node_transitions_json": values["node_transitions_json"],
            "mcp_tool_calls_json": values["mcp_tool_calls_json"],
            "approval_events_json": values["approval_events_json"],
            "execution_status": values["execution_status"],
            "total_latency_ms": values["total_latency_ms"],
            "failure_info": values["failure_info"],
            "attempt_count": WorkflowTrace.attempt_count + 1,
            "updated_at": now,
        }
        if token_usage is not None:
            update_set["token_usage_json"] = values["token_usage_json"]

        try:
            bind = getattr(db, "bind", None)
            if bind is None:
                get_bind = getattr(db, "get_bind", None)
                bind = get_bind() if callable(get_bind) else None
            dialect_name = bind.dialect.name if bind is not None else ""
            if dialect_name == "postgresql":
                stmt = (
                    pg_insert(WorkflowTrace)
                    .values(**values)
                    .on_conflict_do_update(
                        index_elements=["thread_id"],
                        set_=update_set,
                    )
                )
                db.execute(stmt)
                db.commit()
                trace = TraceService.get_trace_by_thread(db, thread_id)
            elif dialect_name == "sqlite":
                stmt = (
                    sqlite_insert(WorkflowTrace)
                    .values(**values)
                    .on_conflict_do_update(
                        index_elements=["thread_id"],
                        set_=update_set,
                    )
                )
                db.execute(stmt)
                db.commit()
                trace = TraceService.get_trace_by_thread(db, thread_id)
            else:
                existing = TraceService.get_trace_by_thread(db, thread_id)
                if existing is None:
                    trace = WorkflowTrace(**values)
                    db.add(trace)
                else:
                    for key, val in update_set.items():
                        if key == "attempt_count":
                            existing.attempt_count = existing.attempt_count + 1
                        else:
                            setattr(existing, key, val)
                    trace = existing
                db.commit()
                db.refresh(trace)

            logger.info(
                "workflow_trace_recorded",
                extra={
                    "thread_id": thread_id,
                    "policy_outcome": policy_outcome,
                    "execution_status": execution_status,
                    "total_latency_ms": total_latency_ms,
                    "attempt_count": trace.attempt_count if trace else None,
                },
            )
            return trace
        except SQLAlchemyError as exc:
            db.rollback()
            logger.warning(
                "workflow_trace_persist_failed",
                extra={"thread_id": thread_id, "error": str(exc)},
            )
            return None

    @staticmethod
    def list_traces(
        db: Session,
        *,
        thread_id: str | None = None,
        limit: int = 50,
    ) -> list[WorkflowTrace]:
        stmt = select(WorkflowTrace).order_by(WorkflowTrace.created_at.desc()).limit(limit)
        if thread_id:
            stmt = stmt.where(WorkflowTrace.thread_id == thread_id)
        return list(db.scalars(stmt).all())

    @staticmethod
    def get_trace_by_thread(db: Session, thread_id: str) -> WorkflowTrace | None:
        return db.scalar(
            select(WorkflowTrace).where(WorkflowTrace.thread_id == thread_id)
        )

    @staticmethod
    def has_any_traces(db: Session) -> bool:
        return db.scalar(select(WorkflowTrace.id).limit(1)) is not None

    @staticmethod
    def list_thread_summaries(
        db: Session,
        *,
        customer_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AgentRunResponse]:
        stmt = select(WorkflowTrace)
        if customer_id:
            stmt = stmt.where(WorkflowTrace.customer_id == customer_id)
        if status:
            stmt = stmt.where(WorkflowTrace.workflow_status == status)
        stmt = (
            stmt.order_by(WorkflowTrace.updated_at.desc(), WorkflowTrace.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        rows = list(db.scalars(stmt).all())
        results: list[AgentRunResponse] = []
        for row in rows:
            policy_decision = _json_loads_or(row.policy_decision_json, None)
            interrupt_payload: dict[str, Any] | None = None
            if row.workflow_status == "awaiting_approval":
                interrupt_payload = {
                    "thread_id": row.thread_id,
                    "customer_id": row.customer_id,
                    "message": "Human reviewer approval is required before execution.",
                    "reason_codes": (
                        policy_decision.get("reason_codes", [])
                        if isinstance(policy_decision, dict)
                        else []
                    ),
                    "explanation": (
                        policy_decision.get("explanation")
                        if isinstance(policy_decision, dict)
                        else None
                    ),
                }
            results.append(
                AgentRunResponse(
                    thread_id=row.thread_id,
                    status=(
                        "awaiting_approval"
                        if row.workflow_status == "awaiting_approval"
                        else "completed"
                    ),
                    customer_id=row.customer_id,
                    customer_request=row.customer_request,
                    extracted_intent=_json_loads_or(row.extracted_intent_json, None),
                    intent_valid=row.intent_valid,
                    extraction_source=row.extraction_source,
                    retrieved_context=None,
                    policy_decision=policy_decision,
                    policy_decisions=_json_loads_or(row.policy_decisions_json, []),
                    approval_status=row.approval_status,
                    approval_reviewer=row.approval_reviewer,
                    approval_notes=row.approval_notes,
                    interrupt_payload=interrupt_payload,
                    execution_result=_json_loads_or(row.execution_result_json, None),
                    final_response=row.final_response,
                    correlation_id=row.correlation_id,
                )
            )
        return results
