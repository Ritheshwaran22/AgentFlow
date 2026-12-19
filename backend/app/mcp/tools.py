from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.mcp.schemas import (
    CancelSubscriptionInput,
    CustomerOrdersOutput,
    ExecuteRefundInput,
    GetCustomerOrdersInput,
    GetOrderDetailsInput,
    GetRefundHistoryInput,
    GetSubscriptionDetailsInput,
    OrderDetailsOutput,
    OrderSummary,
    RefundHistoryOutput,
    RefundSummary,
    SubscriptionDetailsOutput,
    SubscriptionSummary,
)
from app.mcp.security import (
    authorize_mcp_tool_call,
    verify_and_consume_approval_proof,
)
from app.models.customer import Customer
from app.models.order import Order
from app.models.refund import RefundRecord, RefundStatus
from app.models.subscription import Subscription
from app.policy.engine import PolicyEngine
from app.policy.rules import ensure_utc
from app.policy.types import (
    ActionType,
    PolicyDecision,
    PolicyOutcome,
    ProposedAction,
)
from app.services.execution_service import SimulatedExecutionService, SingleExecutionOutcome
from app.services.policy_service import evaluate_proposed_action


class AgentCoreMCPToolService:
    """Service-backed implementation of AgentCore's read and operational MCP tools."""

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session],
        policy_engine: PolicyEngine | None = None,
        app_settings: Settings | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.policy_engine = policy_engine or PolicyEngine()
        self.settings = app_settings or settings
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _current_utc(self) -> datetime:
        return ensure_utc(self.clock())

    def get_customer_orders(self, raw_args: dict[str, Any]) -> dict[str, Any]:
        try:
            args = GetCustomerOrdersInput.model_validate(raw_args)
        except ValidationError as exc:
            raise ToolError(f"Invalid arguments for get_customer_orders: {exc}") from exc

        db = self.session_factory()
        try:
            customer = db.get(Customer, args.customer_id)
            if customer is None:
                return CustomerOrdersOutput(customer_exists=False, orders=[]).model_dump(
                    mode="json"
                )
            rows = list(
                db.scalars(
                    select(Order)
                    .where(Order.customer_id == args.customer_id)
                    .order_by(Order.created_at.desc())
                ).all()
            )
            orders = [
                OrderSummary(
                    id=o.id,
                    order_number=o.order_number,
                    customer_id=o.customer_id,
                    item_name=o.item_name,
                    amount=str(o.amount),
                    currency=o.currency,
                    status=o.status.value,
                    delivered_at=o.delivered_at,
                    created_at=o.created_at,
                )
                for o in rows
            ]
            return CustomerOrdersOutput(customer_exists=True, orders=orders).model_dump(
                mode="json"
            )
        except SQLAlchemyError:
            db.rollback()
            return CustomerOrdersOutput(
                customer_exists=False,
                orders=[],
                error="Database error while retrieving customer orders.",
            ).model_dump(mode="json")
        finally:
            db.close()

    def get_order_details(self, raw_args: dict[str, Any]) -> dict[str, Any]:
        try:
            args = GetOrderDetailsInput.model_validate(raw_args)
        except ValidationError as exc:
            raise ToolError(f"Invalid arguments for get_order_details: {exc}") from exc

        db = self.session_factory()
        try:
            order = db.scalar(
                select(Order).where(Order.order_number == args.order_number)
            )
            if order is None:
                return OrderDetailsOutput(found=False).model_dump(mode="json")
            if order.customer_id != args.customer_id:
                return OrderDetailsOutput(
                    found=False,
                    ownership_mismatch=True,
                    error="Order does not belong to the authenticated customer.",
                ).model_dump(mode="json")

            summary = OrderSummary(
                id=order.id,
                order_number=order.order_number,
                customer_id=order.customer_id,
                item_name=order.item_name,
                amount=str(order.amount),
                currency=order.currency,
                status=order.status.value,
                delivered_at=order.delivered_at,
                created_at=order.created_at,
            )
            return OrderDetailsOutput(found=True, order=summary).model_dump(mode="json")
        except SQLAlchemyError:
            db.rollback()
            return OrderDetailsOutput(
                found=False,
                error="Database error while retrieving order details.",
            ).model_dump(mode="json")
        finally:
            db.close()

    def get_subscription_details(self, raw_args: dict[str, Any]) -> dict[str, Any]:
        try:
            args = GetSubscriptionDetailsInput.model_validate(raw_args)
        except ValidationError as exc:
            raise ToolError(
                f"Invalid arguments for get_subscription_details: {exc}"
            ) from exc

        db = self.session_factory()
        try:
            sub = db.scalar(
                select(Subscription).where(
                    Subscription.subscription_number == args.subscription_number
                )
            )
            if sub is None:
                return SubscriptionDetailsOutput(found=False).model_dump(mode="json")
            if sub.customer_id != args.customer_id:
                return SubscriptionDetailsOutput(
                    found=False,
                    ownership_mismatch=True,
                    error="Subscription does not belong to the authenticated customer.",
                ).model_dump(mode="json")

            summary = SubscriptionSummary(
                id=sub.id,
                subscription_number=sub.subscription_number,
                customer_id=sub.customer_id,
                plan_name=sub.plan_name,
                amount=str(sub.amount),
                currency=sub.currency,
                status=sub.status.value,
                cancel_at_period_end=sub.cancel_at_period_end,
                current_period_end=sub.current_period_end,
            )
            return SubscriptionDetailsOutput(
                found=True, subscription=summary
            ).model_dump(mode="json")
        except SQLAlchemyError:
            db.rollback()
            return SubscriptionDetailsOutput(
                found=False,
                error="Database error while retrieving subscription details.",
            ).model_dump(mode="json")
        finally:
            db.close()

    def get_refund_history(self, raw_args: dict[str, Any]) -> dict[str, Any]:
        try:
            args = GetRefundHistoryInput.model_validate(raw_args)
        except ValidationError as exc:
            raise ToolError(f"Invalid arguments for get_refund_history: {exc}") from exc

        db = self.session_factory()
        try:
            customer = db.get(Customer, args.customer_id)
            if customer is None:
                return RefundHistoryOutput(
                    customer_exists=False, refunds=[], recent_refund_count=0
                ).model_dump(mode="json")

            now_utc = datetime.now(timezone.utc)
            lookback_start = now_utc - timedelta(days=args.lookback_days)
            rows = list(
                db.scalars(
                    select(RefundRecord)
                    .where(
                        RefundRecord.customer_id == args.customer_id,
                        RefundRecord.status.in_(
                            [RefundStatus.APPROVED, RefundStatus.COMPLETED]
                        ),
                    )
                    .order_by(RefundRecord.created_at.desc())
                ).all()
            )
            recent_rows = [
                row for row in rows if ensure_utc(row.created_at) >= lookback_start
            ]
            summaries = [
                RefundSummary(
                    id=r.id,
                    order_id=r.order_id,
                    customer_id=r.customer_id,
                    amount=str(r.amount),
                    currency=r.currency,
                    status=r.status.value,
                    created_at=ensure_utc(r.created_at),
                )
                for r in recent_rows
            ]
            return RefundHistoryOutput(
                customer_exists=True,
                refunds=summaries,
                recent_refund_count=len(summaries),
            ).model_dump(mode="json")
        except SQLAlchemyError:
            db.rollback()
            return RefundHistoryOutput(
                customer_exists=False,
                refunds=[],
                recent_refund_count=0,
                error="Database error while retrieving refund history.",
            ).model_dump(mode="json")
        finally:
            db.close()

    def execute_refund(self, raw_args: dict[str, Any]) -> dict[str, Any]:
        try:
            args = ExecuteRefundInput.model_validate(raw_args)
            caller_decision = PolicyDecision.model_validate(args.policy_decision)
        except ValidationError as exc:
            raise ToolError(f"Invalid arguments for execute_refund: {exc}") from exc

        idempotency_key = f"refund:{args.thread_id}:{args.order_number}"
        if caller_decision.action_type != ActionType.REFUND:
            return SingleExecutionOutcome(
                action_type=ActionType.REFUND,
                target_identifier=args.order_number,
                status="blocked",
                idempotency_key=idempotency_key,
                message="Policy decision action_type mismatch for refund execution.",
            ).model_dump(mode="json")

        proposed = ProposedAction(
            action_type=ActionType.REFUND,
            customer_id=args.customer_id,
            order_number=args.order_number,
            refund_amount=args.refund_amount,
            currency=args.currency,
            reason=args.reason,
        )
        # Always evaluate policy and approval proof expiry against authoritative server UTC time,
        # never trusting caller-provided or stale workflow-submission timestamps.
        eval_dt = self._current_utc()

        db = self.session_factory()
        try:
            fresh_decision = evaluate_proposed_action(
                db, proposed, evaluated_at=eval_dt, engine=self.policy_engine
            )
            blocked_msg = self._check_authorization_gate(
                db=db,
                caller_decision=caller_decision,
                fresh_decision=fresh_decision,
                thread_id=args.thread_id,
                customer_id=args.customer_id,
                approval_status=args.approval_status,
                approval_reviewer=args.approval_reviewer,
                approval_proof=args.approval_proof,
                now_utc=eval_dt,
            )
            if blocked_msg is not None:
                db.rollback()
                return SingleExecutionOutcome(
                    action_type=ActionType.REFUND,
                    target_identifier=args.order_number,
                    status="blocked",
                    idempotency_key=idempotency_key,
                    message=blocked_msg,
                ).model_dump(mode="json")

            exec_result = SimulatedExecutionService.execute_actions(
                db,
                thread_id=args.thread_id,
                actions=[(proposed, fresh_decision)],
                approval_status=args.approval_status,
            )
            if exec_result.overall_status != "succeeded":
                db.rollback()
            if exec_result.outcomes:
                return exec_result.outcomes[0].model_dump(mode="json")
            return SingleExecutionOutcome(
                action_type=ActionType.REFUND,
                target_identifier=args.order_number,
                status=exec_result.overall_status,
                idempotency_key=idempotency_key,
                message=exec_result.error or "Refund execution blocked.",
            ).model_dump(mode="json")
        except SQLAlchemyError:
            db.rollback()
            return SingleExecutionOutcome(
                action_type=ActionType.REFUND,
                target_identifier=args.order_number,
                status="failed",
                idempotency_key=idempotency_key,
                message="Database failure during refund execution.",
            ).model_dump(mode="json")
        finally:
            db.close()

    def cancel_subscription(self, raw_args: dict[str, Any]) -> dict[str, Any]:
        try:
            args = CancelSubscriptionInput.model_validate(raw_args)
            caller_decision = PolicyDecision.model_validate(args.policy_decision)
        except ValidationError as exc:
            raise ToolError(f"Invalid arguments for cancel_subscription: {exc}") from exc

        idempotency_key = f"cancel:{args.thread_id}:{args.subscription_number}"
        if caller_decision.action_type != ActionType.SUBSCRIPTION_CANCELLATION:
            return SingleExecutionOutcome(
                action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                target_identifier=args.subscription_number,
                status="blocked",
                idempotency_key=idempotency_key,
                message="Policy decision action_type mismatch for subscription cancellation.",
            ).model_dump(mode="json")

        proposed = ProposedAction(
            action_type=ActionType.SUBSCRIPTION_CANCELLATION,
            customer_id=args.customer_id,
            subscription_number=args.subscription_number,
            immediate=args.immediate,
            reason=args.reason,
        )
        # Always evaluate policy and approval proof expiry against authoritative server UTC time,
        # never trusting caller-provided or stale workflow-submission timestamps.
        eval_dt = self._current_utc()

        db = self.session_factory()
        try:
            fresh_decision = evaluate_proposed_action(
                db, proposed, evaluated_at=eval_dt, engine=self.policy_engine
            )
            blocked_msg = self._check_authorization_gate(
                db=db,
                caller_decision=caller_decision,
                fresh_decision=fresh_decision,
                thread_id=args.thread_id,
                customer_id=args.customer_id,
                approval_status=args.approval_status,
                approval_reviewer=args.approval_reviewer,
                approval_proof=args.approval_proof,
                now_utc=eval_dt,
            )
            if blocked_msg is not None:
                db.rollback()
                return SingleExecutionOutcome(
                    action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                    target_identifier=args.subscription_number,
                    status="blocked",
                    idempotency_key=idempotency_key,
                    message=blocked_msg,
                ).model_dump(mode="json")

            exec_result = SimulatedExecutionService.execute_actions(
                db,
                thread_id=args.thread_id,
                actions=[(proposed, fresh_decision)],
                approval_status=args.approval_status,
            )
            if exec_result.overall_status != "succeeded":
                db.rollback()
            if exec_result.outcomes:
                return exec_result.outcomes[0].model_dump(mode="json")
            return SingleExecutionOutcome(
                action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                target_identifier=args.subscription_number,
                status=exec_result.overall_status,
                idempotency_key=idempotency_key,
                message=exec_result.error or "Subscription cancellation blocked.",
            ).model_dump(mode="json")
        except SQLAlchemyError:
            db.rollback()
            return SingleExecutionOutcome(
                action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                target_identifier=args.subscription_number,
                status="failed",
                idempotency_key=idempotency_key,
                message="Database failure during subscription cancellation.",
            ).model_dump(mode="json")
        finally:
            db.close()

    def _check_authorization_gate(
        self,
        *,
        db: Session,
        caller_decision: PolicyDecision,
        fresh_decision: PolicyDecision,
        thread_id: str,
        customer_id: str,
        approval_status: str,
        approval_reviewer: str | None,
        approval_proof: str | None,
        now_utc: datetime | None = None,
    ) -> str | None:
        if fresh_decision.outcome == PolicyOutcome.REJECT:
            return f"Execution blocked by deterministic PolicyEngine: {fresh_decision.explanation}"

        if caller_decision.outcome == PolicyOutcome.REJECT:
            return "Execution blocked: caller policy decision indicates REJECT."

        if fresh_decision.outcome == PolicyOutcome.REQUIRE_APPROVAL:
            if approval_status != "approved":
                return "Execution blocked: operation requires authorized human approval."
            if approval_reviewer == customer_id:
                return "Execution blocked: customers cannot approve their own requests."
            valid, err = verify_and_consume_approval_proof(
                db,
                approval_proof,
                thread_id=thread_id,
                customer_id=customer_id,
                reviewer_id=approval_reviewer,
                app_settings=self.settings,
                now_utc=now_utc,
            )
            if not valid:
                return f"Execution blocked: {err}"
        return None


def register_mcp_tools(mcp: FastMCP, service: AgentCoreMCPToolService) -> None:
    """Register all 6 controlled read and operational tools on a FastMCP server."""

    @mcp.tool(name="get_customer_orders")
    def get_customer_orders(customer_id: str, ctx: Context) -> dict[str, Any]:
        """Retrieve orders belonging to the authenticated customer."""
        authorize_mcp_tool_call(ctx, app_settings=service.settings)
        return service.get_customer_orders({"customer_id": customer_id})

    @mcp.tool(name="get_order_details")
    def get_order_details(
        customer_id: str, order_number: str, ctx: Context
    ) -> dict[str, Any]:
        """Retrieve an individual order owned by the authenticated customer."""
        authorize_mcp_tool_call(ctx, app_settings=service.settings)
        return service.get_order_details(
            {"customer_id": customer_id, "order_number": order_number}
        )

    @mcp.tool(name="get_subscription_details")
    def get_subscription_details(
        customer_id: str, subscription_number: str, ctx: Context
    ) -> dict[str, Any]:
        """Retrieve subscription details owned by the authenticated customer."""
        authorize_mcp_tool_call(ctx, app_settings=service.settings)
        return service.get_subscription_details(
            {"customer_id": customer_id, "subscription_number": subscription_number}
        )

    @mcp.tool(name="get_refund_history")
    def get_refund_history(
        customer_id: str, ctx: Context, lookback_days: int = 30
    ) -> dict[str, Any]:
        """Retrieve recent approved/completed refund records for the customer."""
        authorize_mcp_tool_call(ctx, app_settings=service.settings)
        return service.get_refund_history(
            {"customer_id": customer_id, "lookback_days": lookback_days}
        )

    @mcp.tool(name="execute_refund")
    def execute_refund(
        thread_id: str,
        customer_id: str,
        order_number: str,
        refund_amount: Decimal,
        policy_decision: dict[str, Any],
        ctx: Context,
        currency: str | None = None,
        reason: str | None = None,
        approval_status: str = "not_required",
        approval_reviewer: str | None = None,
        approval_proof: str | None = None,
        evaluated_at: str | None = None,
    ) -> dict[str, Any]:
        """Execute a simulated refund after deterministic policy and approval verification."""
        authorize_mcp_tool_call(ctx, app_settings=service.settings)
        return service.execute_refund(
            {
                "thread_id": thread_id,
                "customer_id": customer_id,
                "order_number": order_number,
                "refund_amount": refund_amount,
                "currency": currency,
                "reason": reason,
                "policy_decision": policy_decision,
                "approval_status": approval_status,
                "approval_reviewer": approval_reviewer,
                "approval_proof": approval_proof,
                "evaluated_at": evaluated_at,
            }
        )

    @mcp.tool(name="cancel_subscription")
    def cancel_subscription(
        thread_id: str,
        customer_id: str,
        subscription_number: str,
        policy_decision: dict[str, Any],
        ctx: Context,
        immediate: bool = False,
        reason: str | None = None,
        approval_status: str = "not_required",
        approval_reviewer: str | None = None,
        approval_proof: str | None = None,
        evaluated_at: str | None = None,
    ) -> dict[str, Any]:
        """Execute a simulated cancellation after deterministic policy and approval verification."""
        authorize_mcp_tool_call(ctx, app_settings=service.settings)
        return service.cancel_subscription(
            {
                "thread_id": thread_id,
                "customer_id": customer_id,
                "subscription_number": subscription_number,
                "immediate": immediate,
                "reason": reason,
                "policy_decision": policy_decision,
                "approval_status": approval_status,
                "approval_reviewer": approval_reviewer,
                "approval_proof": approval_proof,
                "evaluated_at": evaluated_at,
            }
        )
