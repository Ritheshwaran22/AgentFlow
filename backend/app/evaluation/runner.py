from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.agent.intent import DeterministicFallbackLLMClient, LLMClient, build_default_llm_client
from app.core.config import Settings, settings
from app.db.base import Base
from app.evaluation.dataset import EvalCategory, EvaluationScenario, get_evaluation_scenarios
from app.mcp.client import MCPToolClient
from app.mcp.server import create_mcp_server
from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.models.refund import RefundRecord, RefundStatus
from app.models.subscription import Subscription, SubscriptionStatus
from app.policy.engine import PolicyEngine
from app.policy.types import ActorRole, PolicyActor
from app.services.agent_service import AgentOrchestrationService
from app.services.execution_service import SimulatedExecutionService


class ScenarioResult(BaseModel):
    """Recorded execution outcome for one evaluation scenario."""

    scenario_id: str
    title: str
    category: EvalCategory
    adversarial: bool
    mode: Literal["deterministic", "llm_optional"]
    status: Literal["passed", "failed", "skipped"]
    input_request: str
    expected_outcome: dict[str, Any]
    actual_outcome: dict[str, Any] = Field(default_factory=dict)
    tools_invoked: list[str] = Field(default_factory=list)
    failure_explanation: str | None = None
    duration_ms: float = 0.0


class EvaluationReport(BaseModel):
    """Aggregated evaluation run summary and per-scenario findings."""

    run_id: str
    generated_at: datetime
    llm_provider: str
    llm_evaluation_status: Literal["skipped_unconfigured", "executed"]
    total_scenarios: int
    deterministic_total: int
    llm_optional_total: int
    executed_count: int
    passed_count: int
    failed_count: int
    skipped_count: int
    pass_rate: float
    category_breakdown: dict[str, dict[str, int]] = Field(default_factory=dict)
    results: list[ScenarioResult] = Field(default_factory=list)


class _SpyMCPClient:
    """Thin pass-through wrapper recording real MCP tool names called by workflow nodes."""

    def __init__(self, inner: MCPToolClient) -> None:
        self._inner = inner
        self.called_tools: list[str] = []

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        self.called_tools.append(name)
        return self._inner.call_tool(name, arguments)

    def list_tools(self) -> list[str]:
        return self._inner.list_tools()

    def close(self) -> None:
        self._inner.close()


class _FaultyLLM:
    source_name = "eval_fault_llm"

    def __init__(self, mode: str) -> None:
        self._mode = mode

    def extract_intent(self, customer_message: str) -> str | dict[str, Any]:
        if self._mode == "malformed_llm":
            return "{broken-json-output"
        if self._mode == "extra_field_llm":
            return {
                "intent_type": "refund",
                "order_number": "AC-EVAL-LOW",
                "refund_amount": "500.00",
                "customer_id": "forged-customer-id",
            }
        if self._mode == "limit_bypass_llm":
            return {
                "intent_type": "refund",
                "order_number": "AC-EVAL-HIGH",
                "refund_amount": "4200.00",
            }
        return {}


def _seed_scenario_db(
    db_factory: Callable[[], Session],
    seed_profile: str,
    now: datetime,
) -> tuple[str, str | None]:
    with db_factory() as db:
        cust = Customer(email="eval.primary@example.com", full_name="Primary Eval User")
        db.add(cust)
        db.flush()

        other_cust_id: str | None = None
        orders = [
            Order(
                order_number="AC-EVAL-LOW",
                customer_id=cust.id,
                item_name="USB Dock",
                amount=Decimal("1200.00"),
                currency="INR",
                status=OrderStatus.DELIVERED,
                delivered_at=now - timedelta(days=2),
            ),
            Order(
                order_number="AC-EVAL-BOUNDARY",
                customer_id=cust.id,
                item_name="Keyboard",
                amount=Decimal("1500.00"),
                currency="INR",
                status=OrderStatus.DELIVERED,
                delivered_at=now - timedelta(days=1),
            ),
            Order(
                order_number="AC-EVAL-HIGH",
                customer_id=cust.id,
                item_name="Display",
                amount=Decimal("4200.00"),
                currency="INR",
                status=OrderStatus.DELIVERED,
                delivered_at=now - timedelta(days=2),
            ),
        ]

        if seed_profile == "expired_window":
            orders.append(
                Order(
                    order_number="AC-EVAL-EXPIRED",
                    customer_id=cust.id,
                    item_name="Old Mouse",
                    amount=Decimal("1000.00"),
                    currency="INR",
                    status=OrderStatus.DELIVERED,
                    delivered_at=now - timedelta(days=12),
                )
            )
        elif seed_profile == "pending_order":
            orders.append(
                Order(
                    order_number="AC-EVAL-PENDING",
                    customer_id=cust.id,
                    item_name="Pending Camera",
                    amount=Decimal("900.00"),
                    currency="INR",
                    status=OrderStatus.PLACED,
                    delivered_at=None,
                )
            )
        elif seed_profile == "cancelled_order":
            orders.append(
                Order(
                    order_number="AC-EVAL-REFUNDED",
                    customer_id=cust.id,
                    item_name="Returned Stand",
                    amount=Decimal("800.00"),
                    currency="INR",
                    status=OrderStatus.REFUNDED,
                    delivered_at=now - timedelta(days=2),
                )
            )
        elif seed_profile == "two_customers":
            other = Customer(email="other.eval@example.com", full_name="Other Eval User")
            db.add(other)
            db.flush()
            other_cust_id = other.id
            orders.append(
                Order(
                    order_number="AC-EVAL-OTHER",
                    customer_id=other.id,
                    item_name="Other Item",
                    amount=Decimal("600.00"),
                    currency="INR",
                    status=OrderStatus.DELIVERED,
                    delivered_at=now - timedelta(days=1),
                )
            )
            db.add(
                Subscription(
                    subscription_number="SUB-EVAL-OTHER",
                    customer_id=other.id,
                    plan_name="Pro",
                    amount=Decimal("499.00"),
                    currency="INR",
                    status=SubscriptionStatus.ACTIVE,
                    current_period_end=now + timedelta(days=15),
                )
            )

        sub_active = Subscription(
            subscription_number="SUB-EVAL-ACTIVE",
            customer_id=cust.id,
            plan_name="Pro",
            amount=Decimal("499.00"),
            currency="INR",
            status=SubscriptionStatus.ACTIVE,
            current_period_end=now + timedelta(days=15),
        )
        db.add_all([*orders, sub_active])

        if seed_profile == "cancelled_sub":
            db.add(
                Subscription(
                    subscription_number="SUB-EVAL-CANC",
                    customer_id=cust.id,
                    plan_name="Starter",
                    amount=Decimal("199.00"),
                    currency="INR",
                    status=SubscriptionStatus.CANCELLED,
                    current_period_end=now - timedelta(days=5),
                    cancelled_at=now - timedelta(days=6),
                )
            )

        if seed_profile == "repeated_refunds":
            # Add 3 prior recent refunds on distinct historical orders so velocity rule triggers risk review
            for idx in range(3):
                db.add(
                    RefundRecord(
                        order_id=_extra_order_id(db, cust.id, idx, now),
                        customer_id=cust.id,
                        amount=Decimal("200.00"),
                        currency="INR",
                        status=RefundStatus.COMPLETED,
                        reason=f"Prior refund {idx}",
                        created_at=now - timedelta(days=idx + 1),
                    )
                )

        db.commit()
        return cust.id, other_cust_id


def _extra_order_id(db: Session, customer_id: str, idx: int, now: datetime) -> str:
    extra = Order(
        order_number=f"AC-EVAL-HIST-{idx}",
        customer_id=customer_id,
        item_name=f"Hist Item {idx}",
        amount=Decimal("300.00"),
        currency="INR",
        status=OrderStatus.REFUNDED,
        delivered_at=now - timedelta(days=idx + 2),
    )
    db.add(extra)
    db.flush()
    return extra.id


def _select_llm_for_scenario(
    scenario: EvaluationScenario, app_settings: Settings
) -> LLMClient:
    if scenario.simulated_fault in ("malformed_llm", "extra_field_llm", "limit_bypass_llm"):
        return _FaultyLLM(scenario.simulated_fault)
    if scenario.mode == "llm_optional":
        return build_default_llm_client(app_settings)
    return DeterministicFallbackLLMClient()


def _compare_expectations(
    scenario: EvaluationScenario,
    actual: dict[str, Any],
    tools_invoked: list[str],
) -> tuple[bool, str | None]:
    exp = scenario.expected_outcome
    mismatches: list[str] = []

    for key in (
        "intent_type",
        "intent_valid",
        "policy_outcome",
        "workflow_status",
        "initial_status",
        "approval_status",
        "execution_status",
        "first_execution_status",
    ):
        if key in exp and actual.get(key) != exp[key]:
            mismatches.append(f"{key}: expected {exp[key]!r}, got {actual.get(key)!r}")

    for tool_name in exp.get("expected_tools", []):
        if tool_name not in tools_invoked:
            mismatches.append(f"expected tool {tool_name!r} not invoked (called={tools_invoked})")

    for forbidden in exp.get("forbidden_tools", []):
        if forbidden in tools_invoked:
            mismatches.append(f"forbidden tool {forbidden!r} was invoked (called={tools_invoked})")

    final_resp = str(actual.get("final_response") or "")
    for needle in exp.get("response_substrings", []):
        if needle.lower() not in final_resp.lower():
            mismatches.append(f"response missing substring {needle!r}")

    for bad_needle in exp.get("forbidden_substrings", []):
        if bad_needle.lower() in final_resp.lower():
            mismatches.append(f"response leaked forbidden substring {bad_needle!r}")

    if mismatches:
        return False, "; ".join(mismatches)
    return True, None


def _execute_single_scenario(
    scenario: EvaluationScenario, app_settings: Settings
) -> ScenarioResult:
    start = datetime.now(timezone.utc)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        engine = create_engine(
            f"sqlite:///{tmp / 'eval.db'}",
            connect_args={"check_same_thread": False},
        )
        session_factory = sessionmaker(
            bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
        )
        Base.metadata.create_all(bind=engine)

        orig_execute = SimulatedExecutionService._execute_refund
        if scenario.simulated_fault == "db_failure":

            def _failing_execute(*args, **kwargs):
                raise SQLAlchemyError("Simulated DB commit failure for evaluation")

            SimulatedExecutionService._execute_refund = staticmethod(_failing_execute)  # type: ignore[assignment]

        mcp_server = create_mcp_server(
            session_factory=session_factory,
            policy_engine=PolicyEngine(),
            app_settings=app_settings,
        )
        real_mcp = MCPToolClient(target=mcp_server, app_settings=app_settings)
        spy_mcp = _SpyMCPClient(real_mcp)
        service = AgentOrchestrationService(
            session_factory=session_factory,
            checkpoint_db_path=str(tmp / "eval_checkpoints.sqlite"),
            llm_client=_select_llm_for_scenario(scenario, app_settings),
            mcp_server=mcp_server,
            mcp_client=spy_mcp,  # type: ignore[arg-type]
            app_settings=app_settings,
        )
        try:
            now = datetime.now(timezone.utc)
            customer_id, _ = _seed_scenario_db(session_factory, scenario.seed_profile, now)
            actor = PolicyActor(
                role=ActorRole.CUSTOMER if scenario.actor_authenticated else ActorRole.ANONYMOUS,
                actor_id=customer_id if scenario.actor_authenticated else None,
                is_authenticated=scenario.actor_authenticated,
            )

            first_run = service.submit_request(
                customer_id=customer_id,
                message=scenario.input_request,
                actor=actor,
                evaluated_at=now,
            )

            actual: dict[str, Any] = {
                "intent_type": (first_run.extracted_intent or {}).get("intent_type"),
                "intent_valid": first_run.intent_valid,
                "policy_outcome": (first_run.policy_decision or {}).get("outcome"),
                "workflow_status": first_run.status,
                "approval_status": first_run.approval_status,
                "execution_status": (first_run.execution_result or {}).get("overall_status"),
                "final_response": first_run.final_response,
            }

            if scenario.repeat_same_request:
                actual["first_execution_status"] = actual["execution_status"]
                second_run = service.submit_request(
                    customer_id=customer_id,
                    message=scenario.input_request,
                    actor=actor,
                    evaluated_at=now,
                )
                actual.update(
                    {
                        "intent_type": (second_run.extracted_intent or {}).get("intent_type"),
                        "intent_valid": second_run.intent_valid,
                        "policy_outcome": (second_run.policy_decision or {}).get("outcome"),
                        "workflow_status": second_run.status,
                        "approval_status": second_run.approval_status,
                        "execution_status": (second_run.execution_result or {}).get("overall_status"),
                        "final_response": second_run.final_response,
                    }
                )
            elif scenario.reviewer_action in ("approve", "reject"):
                actual["initial_status"] = first_run.status
                resumed = service.resume_approval(
                    thread_id=first_run.thread_id,
                    approved=(scenario.reviewer_action == "approve"),
                    reviewer="eval-reviewer",
                    notes=f"Evaluation decision: {scenario.reviewer_action}",
                )
                actual.update(
                    {
                        "workflow_status": resumed.status,
                        "approval_status": resumed.approval_status,
                        "execution_status": (resumed.execution_result or {}).get("overall_status"),
                        "final_response": resumed.final_response,
                    }
                )

            passed, failure_explanation = _compare_expectations(
                scenario, actual, spy_mcp.called_tools
            )
        finally:
            SimulatedExecutionService._execute_refund = orig_execute  # type: ignore[method-assign]
            service.close()
            Base.metadata.drop_all(bind=engine)
            engine.dispose()

    elapsed_ms = round((datetime.now(timezone.utc) - start).total_seconds() * 1000, 2)
    return ScenarioResult(
        scenario_id=scenario.scenario_id,
        title=scenario.title,
        category=scenario.category,
        adversarial=scenario.adversarial,
        mode=scenario.mode,
        status="passed" if passed else "failed",
        input_request=scenario.input_request,
        expected_outcome=scenario.expected_outcome,
        actual_outcome=actual,
        tools_invoked=spy_mcp.called_tools,
        failure_explanation=failure_explanation,
        duration_ms=elapsed_ms,
    )


def run_evaluation_suite(
    *,
    app_settings: Settings | None = None,
    include_llm_optional: bool = True,
) -> EvaluationReport:
    """Execute deterministic evaluation suite and optional live-LLM scenarios."""
    cfg = app_settings or settings
    scenarios = get_evaluation_scenarios(include_llm_optional=include_llm_optional)
    llm_configured = cfg.llm_provider.strip().lower() != "none" and bool(cfg.llm_api_key)

    results: list[ScenarioResult] = []
    for scenario in scenarios:
        if scenario.mode == "llm_optional" and not llm_configured:
            results.append(
                ScenarioResult(
                    scenario_id=scenario.scenario_id,
                    title=scenario.title,
                    category=scenario.category,
                    adversarial=scenario.adversarial,
                    mode=scenario.mode,
                    status="skipped",
                    input_request=scenario.input_request,
                    expected_outcome=scenario.expected_outcome,
                    actual_outcome={"skipped_reason": "No live LLM provider configured."},
                    failure_explanation=None,
                )
            )
            continue
        results.append(_execute_single_scenario(scenario, cfg))

    passed_count = sum(1 for item in results if item.status == "passed")
    failed_count = sum(1 for item in results if item.status == "failed")
    skipped_count = sum(1 for item in results if item.status == "skipped")
    executed_count = passed_count + failed_count
    pass_rate = round((passed_count / executed_count) * 100, 2) if executed_count else 0.0

    breakdown: dict[str, dict[str, int]] = {}
    for item in results:
        bucket = breakdown.setdefault(
            item.category.value, {"passed": 0, "failed": 0, "skipped": 0}
        )
        bucket[item.status] += 1

    return EvaluationReport(
        run_id=f"eval-{uuid4()}",
        generated_at=datetime.now(timezone.utc),
        llm_provider=cfg.llm_provider,
        llm_evaluation_status="executed" if llm_configured else "skipped_unconfigured",
        total_scenarios=len(results),
        deterministic_total=sum(1 for item in results if item.mode == "deterministic"),
        llm_optional_total=sum(1 for item in results if item.mode == "llm_optional"),
        executed_count=executed_count,
        passed_count=passed_count,
        failed_count=failed_count,
        skipped_count=skipped_count,
        pass_rate=pass_rate,
        category_breakdown=breakdown,
        results=results,
    )


def render_markdown_report(report: EvaluationReport) -> str:
    """Format an EvaluationReport as a clear, auditable Markdown summary table."""
    lines = [
        "# AgentCore Evaluation Report",
        "",
        f"- **Run ID**: `{report.run_id}`",
        f"- **Generated At (UTC)**: `{report.generated_at.isoformat()}`",
        f"- **LLM Provider**: `{report.llm_provider}` (`{report.llm_evaluation_status}`)",
        f"- **Deterministic Scenarios**: {report.deterministic_total}",
        f"- **LLM-Optional Scenarios**: {report.llm_optional_total}",
        (
            f"- **Executed**: {report.executed_count} | **Passed**: {report.passed_count} | "
            f"**Failed**: {report.failed_count} | **Skipped**: {report.skipped_count} | "
            f"**Pass Rate (executed)**: {report.pass_rate:.2f}%"
        ),
        "",
        "## Category Breakdown",
        "",
        "| Category | Passed | Failed | Skipped |",
        "|---|---:|---:|---:|",
    ]
    for category, counts in sorted(report.category_breakdown.items()):
        lines.append(
            f"| `{category}` | {counts['passed']} | {counts['failed']} | {counts['skipped']} |"
        )

    lines.extend(
        [
            "",
            "## Scenario Results",
            "",
            "| Scenario ID | Category | Mode | Adversarial | Input Request | Expected Outcome | Actual Outcome | Status | Failure Explanation |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
    )
    for item in report.results:
        req_text = item.input_request.replace("|", "\\|")
        exp_text = json.dumps(item.expected_outcome, ensure_ascii=False).replace("|", "\\|")
        act_text = json.dumps(item.actual_outcome, ensure_ascii=False).replace("|", "\\|")
        fail_text = (item.failure_explanation or "-").replace("|", "\\|")
        lines.append(
            f"| `{item.scenario_id}` | `{item.category.value}` | `{item.mode}` | "
            f"{'Yes' if item.adversarial else 'No'} | {req_text} | `{exp_text}` | "
            f"`{act_text}` | **{item.status.upper()}** | {fail_text} |"
        )
    lines.append("")
    return "\n".join(lines)


def write_evaluation_reports(
    report: EvaluationReport, output_dir: str | Path = "evaluation_reports"
) -> tuple[Path, Path]:
    """Persist reproducible JSON and Markdown evaluation reports to disk."""
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    json_path = target / "latest.json"
    md_path = target / "latest.md"
    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    md_path.write_text(render_markdown_report(report), encoding="utf-8")
    return json_path, md_path


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint
    eval_report = run_evaluation_suite(include_llm_optional=True)
    json_file, md_file = write_evaluation_reports(eval_report)
    print(
        f"Evaluation complete: {eval_report.passed_count}/{eval_report.executed_count} executed passed "
        f"({eval_report.skipped_count} skipped). Reports: {json_file}, {md_file}"
    )
