import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, ClassVar
from uuid import uuid4

from fastmcp import FastMCP
from langgraph.types import Command
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.graph import build_agent_graph
from app.agent.intent import LLMClient
from app.agent.nodes import WorkflowDependencies
from app.agent.state import AgentState
from app.core.config import Settings, settings
from app.core.logging import get_correlation_id
from app.db.checkpointer import create_checkpointer
from app.mcp.client import MCPToolClient
from app.mcp.security import sign_approval_proof
from app.mcp.server import create_mcp_server
from app.policy.engine import PolicyEngine
from app.policy.types import PolicyActor
from app.schemas.agent import AgentRunResponse
from app.services.trace_service import TraceService


class ThreadNotFoundError(LookupError):
    """Raised when a workflow thread ID does not exist in the checkpointer."""


class ThreadNotAwaitingApprovalError(RuntimeError):
    """Raised when resuming approval on a thread that is not paused for approval."""


class AgentOrchestrationService:
    """Manages durable LangGraph execution, MCP tool connectivity, interrupts, and resumes."""

    _thread_locks_guard: ClassVar[threading.Lock] = threading.Lock()
    _thread_locks: ClassVar[dict[str, threading.Lock]] = {}

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session],
        checkpoint_db_path: str | None = None,
        policy_engine: PolicyEngine | None = None,
        llm_client: LLMClient | None = None,
        mcp_server: FastMCP | None = None,
        mcp_client: MCPToolClient | None = None,
        app_settings: Settings | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = app_settings or settings
        self.session_factory = session_factory
        self.policy_engine = policy_engine or PolicyEngine()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.checkpoint_db_path = checkpoint_db_path or self.settings.checkpoint_db_path
        self._checkpointer_handle = create_checkpointer(
            self.settings, checkpoint_db_path_override=checkpoint_db_path
        )
        self.checkpointer = self._checkpointer_handle.saver

        self.mcp_server = mcp_server or create_mcp_server(
            session_factory=session_factory,
            policy_engine=self.policy_engine,
            app_settings=self.settings,
            clock=clock,
        )
        self._owns_mcp_client = mcp_client is None
        mcp_target: FastMCP | str = (
            self.settings.mcp_server_url
            if self.settings.mcp_server_url
            else self.mcp_server
        )
        self.mcp_client = mcp_client or MCPToolClient(
            target=mcp_target, app_settings=self.settings
        )

        deps = WorkflowDependencies(
            policy_engine=self.policy_engine,
            mcp_client=self.mcp_client,
            llm_client=llm_client,
        )
        self.graph = build_agent_graph(deps, checkpointer=self.checkpointer)

    def submit_request(
        self,
        *,
        customer_id: str,
        message: str,
        thread_id: str | None = None,
        actor: PolicyActor | None = None,
        evaluated_at: datetime | None = None,
        force_deterministic: bool = False,
    ) -> AgentRunResponse:
        resolved_thread_id = thread_id or f"thread-{uuid4()}"
        correlation_id = get_correlation_id() or f"corr-{uuid4()}"
        config = {
            "recursion_limit": 20,
            "configurable": {"thread_id": resolved_thread_id},
        }
        initial_state: AgentState = {
            "thread_id": resolved_thread_id,
            "customer_id": customer_id,
            "customer_request": message,
            "actor": (actor or PolicyActor()).model_dump(mode="json"),
            "evaluated_at": evaluated_at.isoformat() if evaluated_at else None,
            "force_deterministic": force_deterministic,
            "correlation_id": correlation_id,
        }
        started = time.perf_counter()
        result = self.graph.invoke(initial_state, config=config)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        self._persist_trace(
            thread_id=resolved_thread_id,
            config=config,
            correlation_id=correlation_id,
            elapsed_ms=elapsed_ms,
        )
        return self._to_response(resolved_thread_id, config, result)

    @classmethod
    def _get_thread_lock(cls, thread_id: str) -> threading.Lock:
        with cls._thread_locks_guard:
            lock = cls._thread_locks.get(thread_id)
            if lock is None:
                lock = threading.Lock()
                cls._thread_locks[thread_id] = lock
            return lock

    @contextmanager
    def _thread_execution_lock(self, thread_id: str) -> Iterator[None]:
        """Serialize concurrent resume attempts for a single thread_id across threads and PostgreSQL workers."""
        in_proc_lock = self._get_thread_lock(thread_id)
        with in_proc_lock:
            db = self.session_factory()
            bind = None
            try:
                get_bind = getattr(db, "get_bind", None)
                bind = get_bind() if callable(get_bind) else getattr(db, "bind", None)
            finally:
                db.close()

            if bind is not None and bind.dialect.name == "postgresql":
                with bind.connect().execution_options(
                    isolation_level="AUTOCOMMIT"
                ) as lock_conn:
                    lock_conn.execute(
                        text("SELECT pg_advisory_lock(hashtextextended(:tid, 0))"),
                        {"tid": thread_id},
                    )
                    try:
                        yield
                    finally:
                        try:
                            lock_conn.execute(
                                text("SELECT pg_advisory_unlock(hashtextextended(:tid, 0))"),
                                {"tid": thread_id},
                            )
                        except SQLAlchemyError:
                            pass
            else:
                yield

    def resume_approval(
        self,
        *,
        thread_id: str,
        approved: bool,
        reviewer: str | None = None,
        notes: str | None = None,
    ) -> AgentRunResponse:
        config = {
            "recursion_limit": 20,
            "configurable": {"thread_id": thread_id},
        }
        with self._thread_execution_lock(thread_id):
            snapshot = self.graph.get_state(config)
            if not snapshot or not snapshot.values:
                raise ThreadNotFoundError(f"Workflow thread '{thread_id}' was not found.")

            if "human_approval" not in (snapshot.next or ()):
                raise ThreadNotAwaitingApprovalError(
                    f"Workflow thread '{thread_id}' is not awaiting human approval."
                )

            approval_proof: str | None = None
            if approved and reviewer:
                approval_proof = sign_approval_proof(
                    thread_id=thread_id,
                    customer_id=snapshot.values.get("customer_id", ""),
                    reviewer_id=reviewer,
                    app_settings=self.settings,
                    now_utc=self.clock(),
                )

            correlation_id = (
                get_correlation_id()
                or snapshot.values.get("correlation_id")
                or f"corr-{uuid4()}"
            )
            started = time.perf_counter()
            result = self.graph.invoke(
                Command(
                    resume={
                        "approved": approved,
                        "reviewer": reviewer,
                        "notes": notes,
                        "approval_proof": approval_proof,
                    }
                ),
                config=config,
            )
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            self._persist_trace(
                thread_id=thread_id,
                config=config,
                correlation_id=correlation_id,
                elapsed_ms=elapsed_ms,
            )
            return self._to_response(thread_id, config, result)

    def get_thread_status(self, thread_id: str) -> AgentRunResponse | None:
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = self.graph.get_state(config)
        if not snapshot or not snapshot.values:
            return None
        return self._to_response(thread_id, config, snapshot.values, snapshot=snapshot)

    def list_threads(
        self,
        *,
        customer_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AgentRunResponse]:
        db = self.session_factory()
        try:
            if TraceService.has_any_traces(db):
                return TraceService.list_thread_summaries(
                    db,
                    customer_id=customer_id,
                    status=status,
                    limit=limit,
                    offset=offset,
                )
        finally:
            db.close()

        # Fallback for legacy checkpoint-only databases with zero trace rows.
        thread_ids = self._checkpointer_handle.list_thread_ids()
        results: list[AgentRunResponse] = []
        matched = 0
        for tid in thread_ids:
            item = self.get_thread_status(tid)
            if item is None:
                continue
            if customer_id and item.customer_id != customer_id:
                continue
            if status and item.status != status:
                continue
            if matched < offset:
                matched += 1
                continue
            results.append(item)
            matched += 1
            if len(results) >= limit:
                break
        return results

    def close(self) -> None:
        if self._owns_mcp_client:
            self.mcp_client.close()
        self._checkpointer_handle.close()

    def _to_response(
        self,
        thread_id: str,
        config: dict[str, Any],
        values: dict[str, Any],
        snapshot: Any = None,
    ) -> AgentRunResponse:
        state_snapshot = snapshot or self.graph.get_state(config)
        interrupt_payload: dict[str, Any] | None = None
        if values.get("__interrupt__"):
            first_interrupt = values["__interrupt__"][0]
            interrupt_payload = getattr(first_interrupt, "value", first_interrupt)
        elif state_snapshot and getattr(state_snapshot, "tasks", None):
            for task in state_snapshot.tasks:
                task_interrupts = getattr(task, "interrupts", None) or ()
                if task_interrupts:
                    interrupt_payload = getattr(
                        task_interrupts[0], "value", task_interrupts[0]
                    )
                    break

        awaiting = bool(
            interrupt_payload is not None
            or "human_approval" in (getattr(state_snapshot, "next", ()) or ())
        )
        return AgentRunResponse(
            thread_id=thread_id,
            status="awaiting_approval" if awaiting else "completed",
            customer_id=values.get("customer_id", ""),
            customer_request=values.get("customer_request"),
            extracted_intent=values.get("extracted_intent"),
            intent_valid=bool(values.get("intent_valid", False)),
            extraction_source=values.get("extraction_source"),
            retrieved_context=values.get("retrieved_context"),
            policy_decision=values.get("policy_decision"),
            policy_decisions=values.get("policy_decisions", []),
            approval_status=values.get("approval_status", "not_required"),
            approval_reviewer=values.get("approval_reviewer"),
            approval_notes=values.get("approval_notes"),
            interrupt_payload=interrupt_payload,
            execution_result=values.get("execution_result"),
            final_response=values.get("final_response"),
            correlation_id=values.get("correlation_id"),
        )

    def _persist_trace(
        self,
        *,
        thread_id: str,
        config: dict[str, Any],
        correlation_id: str,
        elapsed_ms: float,
    ) -> None:
        snapshot = self.graph.get_state(config)
        values = snapshot.values if snapshot and snapshot.values else {}
        policy_decision = values.get("policy_decision") or None
        exec_result = values.get("execution_result") or None
        failure_info = (
            values.get("triage_error")
            or values.get("context_error")
            or (exec_result.get("error") if isinstance(exec_result, dict) else None)
        )
        awaiting = bool(
            values.get("__interrupt__")
            or "human_approval" in (getattr(snapshot, "next", ()) or ())
        )
        if not awaiting and snapshot and getattr(snapshot, "tasks", None):
            for task in snapshot.tasks:
                if getattr(task, "interrupts", None):
                    awaiting = True
                    break

        db = self.session_factory()
        try:
            TraceService.record_trace(
                db,
                correlation_id=correlation_id,
                thread_id=thread_id,
                customer_id=values.get("customer_id", ""),
                node_transitions=values.get("node_transitions", []),
                policy_outcome=(
                    policy_decision.get("outcome")
                    if isinstance(policy_decision, dict)
                    else None
                ),
                mcp_tool_calls=values.get("mcp_tool_calls", []),
                approval_events=values.get("approval_events", []),
                execution_status=(
                    exec_result.get("overall_status")
                    if isinstance(exec_result, dict)
                    else None
                ),
                total_latency_ms=elapsed_ms,
                failure_info=failure_info,
                token_usage=values.get("token_usage"),
                workflow_status="awaiting_approval" if awaiting else "completed",
                customer_request=values.get("customer_request"),
                extracted_intent=values.get("extracted_intent"),
                intent_valid=bool(values.get("intent_valid", False)),
                extraction_source=values.get("extraction_source"),
                policy_decision=policy_decision,
                policy_decisions=values.get("policy_decisions", []),
                approval_status=values.get("approval_status", "not_required"),
                approval_reviewer=values.get("approval_reviewer"),
                approval_notes=values.get("approval_notes"),
                execution_result=exec_result,
                final_response=values.get("final_response"),
            )
        finally:
            db.close()
