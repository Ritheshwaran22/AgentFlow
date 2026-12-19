from typing import Any

__all__ = [
    "AgentOrchestrationService",
    "ExecutionResult",
    "SimulatedExecutionService",
    "SingleExecutionOutcome",
    "ThreadNotAwaitingApprovalError",
    "ThreadNotFoundError",
    "TraceService",
    "evaluate_proposed_action",
]


def __getattr__(name: str) -> Any:
    if name in (
        "AgentOrchestrationService",
        "ThreadNotAwaitingApprovalError",
        "ThreadNotFoundError",
    ):
        from app.services import agent_service

        return getattr(agent_service, name)
    if name in ("ExecutionResult", "SimulatedExecutionService", "SingleExecutionOutcome"):
        from app.services import execution_service

        return getattr(execution_service, name)
    if name == "evaluate_proposed_action":
        from app.services import policy_service

        return getattr(policy_service, name)
    if name == "TraceService":
        from app.services import trace_service

        return getattr(trace_service, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
