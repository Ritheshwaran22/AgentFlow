import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthPrincipal,
    ReviewerPrincipal,
    assert_customer_access,
    require_authorized_reviewer,
    require_caller_principal,
    resolve_reviewer_from_request,
)
from app.core.config import BACKEND_DIR, settings
from app.db.seed_demo import restore_demo_baseline
from app.db.session import get_db
from app.models.execution import ActionExecution
from app.models.trace import WorkflowTrace
from app.policy.types import ActorRole, PolicyActor
from app.schemas.agent import (
    AgentApprovalResume,
    AgentRequestCreate,
    AgentRunResponse,
    EvaluationReportResponse,
    ExecutionAuditRead,
    ReviewerIdentityRead,
    WorkflowTraceRead,
)
from app.services.agent_service import (
    AgentOrchestrationService,
    ThreadNotAwaitingApprovalError,
    ThreadNotFoundError,
)
from app.services.trace_service import TraceService

router = APIRouter(prefix="/agent", tags=["agent"])


def get_agent_service(request: Request) -> AgentOrchestrationService:
    service = getattr(request.app.state, "agent_service", None)
    if service is None:
        from app.main import ensure_runtime_initialized

        ensure_runtime_initialized(request.app, include_agent=True)
        service = getattr(request.app.state, "agent_service", None)
    if service is None:
        startup_err = getattr(request.app.state, "startup_error", None)
        detail = (
            f"Agent orchestration service is unavailable ({startup_err})."
            if startup_err
            else "Agent orchestration service is not initialized."
        )
        raise HTTPException(status_code=503, detail=detail)
    return service


@router.post(
    "/requests",
    response_model=AgentRunResponse,
    summary="Submit a customer-operations request to the LangGraph workflow",
)
def submit_agent_request(
    payload: AgentRequestCreate,
    service: Annotated[AgentOrchestrationService, Depends(get_agent_service)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
) -> AgentRunResponse:
    # Enforce authenticated customer ownership and prevent actor role escalation.
    assert_customer_access(principal, payload.customer_id)
    target_customer_id = (
        principal.customer_id
        if principal.role == "customer" and principal.customer_id is not None
        else payload.customer_id
    )
    safe_actor = PolicyActor(
        role=ActorRole.ANONYMOUS if not payload.actor.is_authenticated else ActorRole.CUSTOMER,
        actor_id=target_customer_id,
        is_authenticated=payload.actor.is_authenticated,
    )
    return service.submit_request(
        customer_id=target_customer_id,
        message=payload.message,
        thread_id=payload.thread_id,
        actor=safe_actor,
    )


@router.post(
    "/threads/{thread_id}/approval",
    response_model=AgentRunResponse,
    summary="Approve or reject a paused LangGraph workflow thread (requires authorized reviewer)",
)
def resume_thread_approval(
    thread_id: str,
    payload: AgentApprovalResume,
    service: Annotated[AgentOrchestrationService, Depends(get_agent_service)],
    reviewer_principal: Annotated[ReviewerPrincipal, Depends(require_authorized_reviewer)],
) -> AgentRunResponse:
    existing = service.get_thread_status(thread_id)
    if existing is not None and existing.customer_id == reviewer_principal.reviewer_id:
        raise HTTPException(
            status_code=403,
            detail="Self-approval forbidden: customers cannot approve their own requests.",
        )

    try:
        return service.resume_approval(
            thread_id=thread_id,
            approved=payload.approved,
            reviewer=reviewer_principal.reviewer_id,
            notes=payload.notes,
        )
    except ThreadNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ThreadNotAwaitingApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get(
    "/reviewer/me",
    response_model=ReviewerIdentityRead,
    summary="Verify reviewer credentials and return server-resolved reviewer identity",
)
def get_current_reviewer(
    reviewer_principal: Annotated[ReviewerPrincipal, Depends(require_authorized_reviewer)],
) -> ReviewerIdentityRead:
    return ReviewerIdentityRead(
        reviewer_id=reviewer_principal.reviewer_id,
        role=reviewer_principal.role,
    )


@router.get(
    "/threads",
    response_model=list[AgentRunResponse],
    summary="List workflow threads (reviewer auth required unless scoped to caller customer_id)",
)
def list_agent_threads(
    request: Request,
    service: Annotated[AgentOrchestrationService, Depends(get_agent_service)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
    db: Annotated[Session, Depends(get_db)],
    customer_id: str | None = None,
    status: Literal["awaiting_approval", "completed"] | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    authorization: Annotated[str | None, Header()] = None,
    x_reviewer_token: Annotated[str | None, Header(alias="X-Reviewer-Token")] = None,
) -> list[AgentRunResponse]:
    if not customer_id:
        resolve_reviewer_from_request(request, authorization, x_reviewer_token, db=db)
        return service.list_threads(
            customer_id=None, status=status, limit=limit, offset=offset
        )

    assert_customer_access(principal, customer_id)
    return service.list_threads(
        customer_id=customer_id, status=status, limit=limit, offset=offset
    )


@router.get(
    "/executions",
    response_model=list[ExecutionAuditRead],
    summary="List simulated execution and idempotency audit records (requires authorized reviewer)",
)
def list_execution_audit(
    db: Annotated[Session, Depends(get_db)],
    _reviewer: Annotated[ReviewerPrincipal, Depends(require_authorized_reviewer)],
) -> list[ActionExecution]:
    return list(
        db.scalars(
            select(ActionExecution).order_by(ActionExecution.created_at.desc())
        ).all()
    )


@router.get(
    "/threads/{thread_id}",
    response_model=AgentRunResponse,
    summary="Inspect durable checkpoint state for an agent thread",
)
def get_thread_status(
    thread_id: str,
    service: Annotated[AgentOrchestrationService, Depends(get_agent_service)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
) -> AgentRunResponse:
    state = service.get_thread_status(thread_id)
    if state is None:
        raise HTTPException(
            status_code=404, detail=f"Workflow thread '{thread_id}' was not found."
        )
    assert_customer_access(principal, state.customer_id)
    return state


def _trace_to_read(trace: WorkflowTrace) -> WorkflowTraceRead:
    return WorkflowTraceRead(
        id=trace.id,
        correlation_id=trace.correlation_id,
        thread_id=trace.thread_id,
        customer_id=trace.customer_id,
        node_transitions=json.loads(trace.node_transitions_json or "[]"),
        policy_outcome=trace.policy_outcome,
        mcp_tool_calls=json.loads(trace.mcp_tool_calls_json or "[]"),
        approval_events=json.loads(trace.approval_events_json or "[]"),
        execution_status=trace.execution_status,
        total_latency_ms=trace.total_latency_ms,
        failure_info=trace.failure_info,
        token_usage=json.loads(trace.token_usage_json) if trace.token_usage_json else None,
        attempt_count=trace.attempt_count,
        created_at=trace.created_at,
    )


@router.get(
    "/traces",
    response_model=list[WorkflowTraceRead],
    summary="List persisted LangGraph workflow execution traces (requires authorized reviewer)",
)
def list_workflow_traces(
    db: Annotated[Session, Depends(get_db)],
    _reviewer: Annotated[ReviewerPrincipal, Depends(require_authorized_reviewer)],
    thread_id: str | None = None,
    limit: int = 50,
) -> list[WorkflowTraceRead]:
    safe_limit = max(1, min(limit, 200))
    rows = TraceService.list_traces(db, thread_id=thread_id, limit=safe_limit)
    return [_trace_to_read(item) for item in rows]


@router.get(
    "/traces/{thread_id}",
    response_model=WorkflowTraceRead,
    summary="Inspect persisted execution trace for a workflow thread (requires authorized reviewer)",
)
def get_workflow_trace(
    thread_id: str,
    db: Annotated[Session, Depends(get_db)],
    _reviewer: Annotated[ReviewerPrincipal, Depends(require_authorized_reviewer)],
) -> WorkflowTraceRead:
    row = TraceService.get_trace_by_thread(db, thread_id)
    if row is None:
        raise HTTPException(
            status_code=404, detail=f"Trace for workflow thread '{thread_id}' was not found."
        )
    return _trace_to_read(row)


@router.get(
    "/evaluations/latest",
    response_model=EvaluationReportResponse,
    summary="Return the latest executed evaluation report JSON if generated (requires authorized reviewer)",
)
def get_latest_evaluation_report(
    _reviewer: Annotated[ReviewerPrincipal, Depends(require_authorized_reviewer)],
) -> EvaluationReportResponse:
    report_path = BACKEND_DIR / "evaluation_reports" / "latest.json"
    if not report_path.exists():
        return EvaluationReportResponse(available=False, report=None)
    return EvaluationReportResponse(
        available=True,
        report=json.loads(report_path.read_text(encoding="utf-8")),
    )


@router.post(
    "/demo/restore",
    summary="Safely restore baseline demo customers and approval workflows (requires reviewer auth)",
)
def restore_operations_demo_data(
    service: Annotated[AgentOrchestrationService, Depends(get_agent_service)],
    _reviewer: Annotated[ReviewerPrincipal, Depends(require_authorized_reviewer)],
) -> dict[str, int | bool]:
    if not settings.public_demo_mode and settings.is_production:
        raise HTTPException(
            status_code=403,
            detail="Demo baseline restore is disabled in non-demo production environments.",
        )
    summary = restore_demo_baseline(agent_service=service)
    return {
        "restored": True,
        "seeded_records": summary["seeded_records"],
        "baseline_threads": summary["baseline_threads"],
    }
