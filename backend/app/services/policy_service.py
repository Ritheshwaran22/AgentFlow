from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.order import Order
from app.models.refund import RefundRecord, RefundStatus
from app.models.subscription import Subscription
from app.policy.engine import PolicyEngine
from app.policy.rules import ensure_utc
from app.policy.types import (
    ActionType,
    CustomerSnapshot,
    OrderSnapshot,
    PolicyContext,
    PolicyDecision,
    ProposedAction,
    SubscriptionSnapshot,
)


def _resolve_order(
    db: Session, order_id: str | None, order_number: str | None
) -> tuple[Order | None, bool]:
    by_id = db.get(Order, order_id) if order_id else None
    by_number = (
        db.scalar(select(Order).where(Order.order_number == order_number))
        if order_number
        else None
    )

    if order_id and order_number:
        if by_id is None or by_number is None or by_id.id != by_number.id:
            return None, True
        return by_id, False

    return (by_id if order_id else by_number), False


def _resolve_subscription(
    db: Session, subscription_id: str | None, subscription_number: str | None
) -> tuple[Subscription | None, bool]:
    by_id = db.get(Subscription, subscription_id) if subscription_id else None
    by_number = (
        db.scalar(
            select(Subscription).where(
                Subscription.subscription_number == subscription_number
            )
        )
        if subscription_number
        else None
    )

    if subscription_id and subscription_number:
        if by_id is None or by_number is None or by_id.id != by_number.id:
            return None, True
        return by_id, False

    return (by_id if subscription_id else by_number), False


def evaluate_proposed_action(
    db: Session,
    action: ProposedAction,
    *,
    evaluated_at: datetime | None = None,
    engine: PolicyEngine | None = None,
) -> PolicyDecision:
    """Load read-only customer/order/subscription context from DB and run policy evaluation.

    Never executes refunds, cancellations, or database writes.
    """
    policy_engine = engine or PolicyEngine()
    now_utc = ensure_utc(evaluated_at) if evaluated_at else datetime.now(timezone.utc)

    customer = db.get(Customer, action.customer_id) if action.customer_id else None
    customer_snapshot = (
        CustomerSnapshot.model_validate(customer) if customer is not None else None
    )

    order_snapshot: OrderSnapshot | None = None
    subscription_snapshot: SubscriptionSnapshot | None = None
    prior_refund_timestamps: list[datetime] = []
    target_conflict = False

    if action.action_type == ActionType.REFUND:
        order, target_conflict = _resolve_order(
            db, action.order_id, action.order_number
        )
        if order is not None:
            order_snapshot = OrderSnapshot(
                id=order.id,
                order_number=order.order_number,
                customer_id=order.customer_id,
                amount=order.amount,
                currency=order.currency,
                status=order.status.value,
                delivered_at=order.delivered_at,
                created_at=order.created_at,
            )

        if customer is not None:
            lookback_start = now_utc - timedelta(
                days=policy_engine.config.repeated_refund_lookback_days
            )
            refund_rows = list(
                db.scalars(
                    select(RefundRecord.created_at).where(
                        RefundRecord.customer_id == customer.id,
                        RefundRecord.status.in_(
                            [RefundStatus.APPROVED, RefundStatus.COMPLETED]
                        ),
                    )
                ).all()
            )
            prior_refund_timestamps = [
                ts for ts in refund_rows if ensure_utc(ts) >= lookback_start
            ]

    elif action.action_type == ActionType.SUBSCRIPTION_CANCELLATION:
        subscription, target_conflict = _resolve_subscription(
            db, action.subscription_id, action.subscription_number
        )
        if subscription is not None:
            subscription_snapshot = SubscriptionSnapshot(
                id=subscription.id,
                subscription_number=subscription.subscription_number,
                customer_id=subscription.customer_id,
                plan_name=subscription.plan_name,
                amount=subscription.amount,
                currency=subscription.currency,
                status=subscription.status.value,
                cancel_at_period_end=subscription.cancel_at_period_end,
                current_period_end=subscription.current_period_end,
            )

    context = PolicyContext(
        customer=customer_snapshot,
        order=order_snapshot,
        subscription=subscription_snapshot,
        prior_refund_timestamps=prior_refund_timestamps,
        target_conflict=target_conflict,
        evaluated_at=now_utc,
    )
    return policy_engine.evaluate(action, context)
