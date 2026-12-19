from datetime import datetime, timezone
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.execution import ActionExecution, ExecutionStatus
from app.models.order import Order, OrderStatus
from app.models.refund import RefundRecord, RefundStatus
from app.models.subscription import Subscription, SubscriptionStatus
from app.policy.types import ActionType, PolicyDecision, PolicyOutcome, ProposedAction


class SingleExecutionOutcome(BaseModel):
    """Outcome of executing (or blocking) a single operational action."""

    action_type: ActionType
    target_identifier: str
    status: str
    simulated: bool = True
    idempotency_key: str
    execution_id: str | None = None
    refund_record_id: str | None = None
    message: str


class ExecutionResult(BaseModel):
    """Aggregated outcome across all operations attempted in a workflow turn."""

    overall_status: str
    simulated: bool = True
    outcomes: list[SingleExecutionOutcome] = Field(default_factory=list)
    error: str | None = None


def _is_execution_permitted(decision: PolicyDecision, approval_status: str | None) -> bool:
    if decision.outcome == PolicyOutcome.ALLOW:
        return True
    if decision.outcome == PolicyOutcome.REQUIRE_APPROVAL:
        return approval_status == "approved"
    return False


class SimulatedExecutionService:
    """Executes policy-permitted refunds and cancellations safely in-database.

    No real payment or external billing provider is ever connected.
    """

    @staticmethod
    def execute_actions(
        db: Session,
        *,
        thread_id: str,
        actions: list[tuple[ProposedAction, PolicyDecision]],
        approval_status: str | None,
    ) -> ExecutionResult:
        if not actions:
            return ExecutionResult(
                overall_status="failed",
                error="No executable actions were provided.",
            )

        outcomes: list[SingleExecutionOutcome] = []
        for action, decision in actions:
            if not _is_execution_permitted(decision, approval_status):
                return ExecutionResult(
                    overall_status="blocked",
                    outcomes=outcomes,
                    error=(
                        f"Execution refused: action '{action.action_type.value}' has policy "
                        f"outcome '{decision.outcome.value}' and approval status '{approval_status}'."
                    ),
                )

            if action.action_type == ActionType.REFUND:
                outcome = SimulatedExecutionService._execute_refund(
                    db=db, thread_id=thread_id, action=action
                )
            elif action.action_type == ActionType.SUBSCRIPTION_CANCELLATION:
                outcome = SimulatedExecutionService._execute_cancellation(
                    db=db, thread_id=thread_id, action=action
                )
            else:
                outcome = SingleExecutionOutcome(
                    action_type=action.action_type,
                    target_identifier="unknown",
                    status="failed",
                    idempotency_key=f"{thread_id}:{action.action_type.value}:unknown",
                    message=f"Unsupported execution action type: {action.action_type.value}",
                )

            outcomes.append(outcome)

        statuses = {item.status for item in outcomes}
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

        error_msgs = [o.message for o in outcomes if o.status == "failed"]
        return ExecutionResult(
            overall_status=overall,
            outcomes=outcomes,
            error="; ".join(error_msgs) if error_msgs else None,
        )

    @staticmethod
    def _execute_refund(
        db: Session, *, thread_id: str, action: ProposedAction
    ) -> SingleExecutionOutcome:
        target_ref = action.order_number or action.order_id or "unknown"
        idempotency_key = f"refund:{thread_id}:{target_ref}"

        try:
            order = (
                db.get(Order, action.order_id)
                if action.order_id
                else db.scalar(select(Order).where(Order.order_number == action.order_number))
            )
            if order is None:
                return SingleExecutionOutcome(
                    action_type=ActionType.REFUND,
                    target_identifier=target_ref,
                    status="failed",
                    idempotency_key=idempotency_key,
                    message=f"Order '{target_ref}' no longer exists during execution.",
                )

            if order.customer_id != action.customer_id:
                return SingleExecutionOutcome(
                    action_type=ActionType.REFUND,
                    target_identifier=order.order_number,
                    status="failed",
                    idempotency_key=idempotency_key,
                    message="Execution blocked due to customer ownership mismatch.",
                )

            existing_execution = db.scalar(
                select(ActionExecution).where(
                    (ActionExecution.idempotency_key == idempotency_key)
                    | (ActionExecution.operation_key == f"refund:order:{order.id}")
                )
            )
            existing_refund = db.scalar(
                select(RefundRecord).where(
                    RefundRecord.order_id == order.id,
                    RefundRecord.status.in_(
                        [RefundStatus.APPROVED, RefundStatus.COMPLETED]
                    ),
                )
            )
            if (
                existing_execution is not None
                or existing_refund is not None
                or order.status == OrderStatus.REFUNDED
            ):
                return SingleExecutionOutcome(
                    action_type=ActionType.REFUND,
                    target_identifier=order.order_number,
                    status="duplicate_blocked",
                    idempotency_key=idempotency_key,
                    execution_id=existing_execution.id if existing_execution else None,
                    refund_record_id=existing_refund.id if existing_refund else None,
                    message=(
                        f"Duplicate refund prevented for order '{order.order_number}': "
                        "a refund has already been recorded."
                    ),
                )

            refund_amount = action.refund_amount or Decimal(0)
            refund_record = RefundRecord(
                order_id=order.id,
                customer_id=order.customer_id,
                amount=refund_amount,
                currency=order.currency,
                reason=action.reason or "Simulated refund via AgentCore workflow",
                status=RefundStatus.COMPLETED,
            )
            order.status = OrderStatus.REFUNDED

            execution_record = ActionExecution(
                thread_id=thread_id,
                idempotency_key=idempotency_key,
                operation_key=f"refund:order:{order.id}",
                customer_id=order.customer_id,
                action_type=ActionType.REFUND.value,
                target_identifier=order.order_number,
                amount=refund_amount,
                currency=order.currency,
                status=ExecutionStatus.SUCCEEDED,
                simulated=True,
                message=(
                    f"Simulated refund of ₹{refund_amount} completed for order "
                    f"'{order.order_number}'."
                ),
            )
            db.add(refund_record)
            db.add(execution_record)
            db.commit()
            db.refresh(refund_record)
            db.refresh(execution_record)

            return SingleExecutionOutcome(
                action_type=ActionType.REFUND,
                target_identifier=order.order_number,
                status="succeeded",
                idempotency_key=idempotency_key,
                execution_id=execution_record.id,
                refund_record_id=refund_record.id,
                message=execution_record.message,
            )
        except IntegrityError as exc:
            db.rollback()
            return SingleExecutionOutcome(
                action_type=ActionType.REFUND,
                target_identifier=target_ref,
                status="duplicate_blocked",
                idempotency_key=idempotency_key,
                message=f"Duplicate refund blocked by idempotency constraint: {exc}",
            )
        except SQLAlchemyError as exc:
            db.rollback()
            return SingleExecutionOutcome(
                action_type=ActionType.REFUND,
                target_identifier=target_ref,
                status="failed",
                idempotency_key=idempotency_key,
                message=f"Database error while recording simulated refund: {exc}",
            )

    @staticmethod
    def _execute_cancellation(
        db: Session, *, thread_id: str, action: ProposedAction
    ) -> SingleExecutionOutcome:
        target_ref = action.subscription_number or action.subscription_id or "unknown"
        idempotency_key = f"cancel:{thread_id}:{target_ref}"

        try:
            subscription = (
                db.get(Subscription, action.subscription_id)
                if action.subscription_id
                else db.scalar(
                    select(Subscription).where(
                        Subscription.subscription_number == action.subscription_number
                    )
                )
            )
            if subscription is None:
                return SingleExecutionOutcome(
                    action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                    target_identifier=target_ref,
                    status="failed",
                    idempotency_key=idempotency_key,
                    message=f"Subscription '{target_ref}' no longer exists during execution.",
                )

            if subscription.customer_id != action.customer_id:
                return SingleExecutionOutcome(
                    action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                    target_identifier=subscription.subscription_number,
                    status="failed",
                    idempotency_key=idempotency_key,
                    message="Execution blocked due to subscription ownership mismatch.",
                )

            existing_execution = db.scalar(
                select(ActionExecution).where(
                    (ActionExecution.idempotency_key == idempotency_key)
                    | (
                        ActionExecution.operation_key
                        == f"cancel:subscription:{subscription.id}"
                    )
                )
            )
            if (
                existing_execution is not None
                or subscription.status == SubscriptionStatus.CANCELLED
            ):
                return SingleExecutionOutcome(
                    action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                    target_identifier=subscription.subscription_number,
                    status="duplicate_blocked",
                    idempotency_key=idempotency_key,
                    execution_id=existing_execution.id if existing_execution else None,
                    message=(
                        f"Duplicate cancellation prevented for subscription "
                        f"'{subscription.subscription_number}': already cancelled."
                    ),
                )

            subscription.status = SubscriptionStatus.CANCELLED
            subscription.cancelled_at = datetime.now(timezone.utc)
            subscription.cancel_at_period_end = not action.immediate

            execution_record = ActionExecution(
                thread_id=thread_id,
                idempotency_key=idempotency_key,
                operation_key=f"cancel:subscription:{subscription.id}",
                customer_id=subscription.customer_id,
                action_type=ActionType.SUBSCRIPTION_CANCELLATION.value,
                target_identifier=subscription.subscription_number,
                amount=subscription.amount,
                currency=subscription.currency,
                status=ExecutionStatus.SUCCEEDED,
                simulated=True,
                message=(
                    f"Simulated subscription cancellation completed for "
                    f"'{subscription.subscription_number}'."
                ),
            )
            db.add(execution_record)
            db.commit()
            db.refresh(execution_record)

            return SingleExecutionOutcome(
                action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                target_identifier=subscription.subscription_number,
                status="succeeded",
                idempotency_key=idempotency_key,
                execution_id=execution_record.id,
                message=execution_record.message,
            )
        except IntegrityError as exc:
            db.rollback()
            return SingleExecutionOutcome(
                action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                target_identifier=target_ref,
                status="duplicate_blocked",
                idempotency_key=idempotency_key,
                message=f"Duplicate cancellation blocked by idempotency constraint: {exc}",
            )
        except SQLAlchemyError as exc:
            db.rollback()
            return SingleExecutionOutcome(
                action_type=ActionType.SUBSCRIPTION_CANCELLATION,
                target_identifier=target_ref,
                status="failed",
                idempotency_key=idempotency_key,
                message=f"Database error while recording simulated cancellation: {exc}",
            )
