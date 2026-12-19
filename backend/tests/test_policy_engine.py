from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.policy import (
    ActionType,
    ActorRole,
    CustomerSnapshot,
    OrderSnapshot,
    PolicyActor,
    PolicyContext,
    PolicyEngine,
    PolicyOutcome,
    ProposedAction,
    ReasonCode,
    SubscriptionSnapshot,
)

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)


def _customer(customer_id: str = "cust-1") -> CustomerSnapshot:
    return CustomerSnapshot(id=customer_id, email="asha@example.com")


def _order(
    *,
    order_id: str = "ord-1",
    order_number: str = "AC-1001",
    customer_id: str = "cust-1",
    amount: Decimal = Decimal("2500.00"),
    currency: str = "INR",
    status: str = "delivered",
    delivered_at: datetime | None = NOW - timedelta(days=2),
) -> OrderSnapshot:
    return OrderSnapshot(
        id=order_id,
        order_number=order_number,
        customer_id=customer_id,
        amount=amount,
        currency=currency,
        status=status,
        delivered_at=delivered_at,
        created_at=NOW - timedelta(days=4),
    )


def _subscription(
    *,
    subscription_id: str = "sub-1",
    subscription_number: str = "SUB-1001",
    customer_id: str = "cust-1",
    amount: Decimal = Decimal("999.00"),
    currency: str = "INR",
    status: str = "active",
) -> SubscriptionSnapshot:
    return SubscriptionSnapshot(
        id=subscription_id,
        subscription_number=subscription_number,
        customer_id=customer_id,
        plan_name="Pro Monthly",
        amount=amount,
        currency=currency,
        status=status,
    )


def test_eligible_refund_below_1500_is_allowed():
    engine = PolicyEngine()
    decision = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("1200.00"),
        ),
        PolicyContext(customer=_customer(), order=_order(), evaluated_at=NOW),
    )
    assert decision.outcome == PolicyOutcome.ALLOW
    assert decision.requires_human_approval is False
    assert decision.reason_codes == [ReasonCode.AUTO_REFUND_ELIGIBLE]
    assert decision.explanation


def test_refund_exactly_1500_is_allowed():
    engine = PolicyEngine()
    decision = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("1500.00"),
        ),
        PolicyContext(customer=_customer(), order=_order(), evaluated_at=NOW),
    )
    assert decision.outcome == PolicyOutcome.ALLOW
    assert decision.requires_human_approval is False
    assert decision.reason_codes == [ReasonCode.AUTO_REFUND_ELIGIBLE]


def test_refund_above_1500_requires_approval():
    engine = PolicyEngine()
    decision = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("1500.01"),
        ),
        PolicyContext(customer=_customer(), order=_order(), evaluated_at=NOW),
    )
    assert decision.outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert decision.requires_human_approval is True
    assert decision.reason_codes == [ReasonCode.REFUND_ABOVE_AUTO_LIMIT]


def test_refund_on_day_7_boundary_is_allowed_and_after_7_days_is_rejected():
    engine = PolicyEngine()
    at_boundary = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("500.00"),
        ),
        PolicyContext(
            customer=_customer(),
            order=_order(delivered_at=NOW - timedelta(days=7)),
            evaluated_at=NOW,
        ),
    )
    assert at_boundary.outcome == PolicyOutcome.ALLOW

    expired = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("500.00"),
        ),
        PolicyContext(
            customer=_customer(),
            order=_order(delivered_at=NOW - timedelta(days=7, seconds=1)),
            evaluated_at=NOW,
        ),
    )
    assert expired.outcome == PolicyOutcome.REJECT
    assert expired.requires_human_approval is False
    assert ReasonCode.RETURN_WINDOW_EXPIRED in expired.reason_codes


def test_reject_precedence_overrides_approval_rules():
    engine = PolicyEngine()
    decision = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("2200.00"),
        ),
        PolicyContext(
            customer=_customer(),
            order=_order(delivered_at=NOW - timedelta(days=12)),
            recent_refund_count=3,
            evaluated_at=NOW,
        ),
    )
    assert decision.outcome == PolicyOutcome.REJECT
    assert decision.reason_codes == [ReasonCode.RETURN_WINDOW_EXPIRED]


def test_wrong_customer_ownership_for_refund_is_rejected():
    engine = PolicyEngine()
    decision = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("500.00"),
        ),
        PolicyContext(
            customer=_customer("cust-1"),
            order=_order(customer_id="cust-2"),
            evaluated_at=NOW,
        ),
    )
    assert decision.outcome == PolicyOutcome.REJECT
    assert decision.reason_codes == [ReasonCode.OWNERSHIP_MISMATCH]


def test_repeated_refund_pattern_triggers_approval():
    engine = PolicyEngine()
    below_threshold = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("700.00"),
        ),
        PolicyContext(
            customer=_customer(),
            order=_order(),
            prior_refund_timestamps=[NOW - timedelta(days=5)],
            evaluated_at=NOW,
        ),
    )
    assert below_threshold.outcome == PolicyOutcome.ALLOW

    old_refunds_outside_lookback = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("700.00"),
        ),
        PolicyContext(
            customer=_customer(),
            order=_order(),
            prior_refund_timestamps=[
                NOW - timedelta(days=40),
                NOW - timedelta(days=45),
            ],
            evaluated_at=NOW,
        ),
    )
    assert old_refunds_outside_lookback.outcome == PolicyOutcome.ALLOW

    repeated = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("700.00"),
        ),
        PolicyContext(
            customer=_customer(),
            order=_order(),
            prior_refund_timestamps=[
                NOW - timedelta(days=3),
                NOW - timedelta(days=10),
            ],
            evaluated_at=NOW,
        ),
    )
    assert repeated.outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert repeated.requires_human_approval is True
    assert repeated.reason_codes == [ReasonCode.REPEATED_REFUND_RISK]


def test_combined_high_amount_and_repeated_refund_reports_both_codes():
    engine = PolicyEngine()
    decision = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("2000.00"),
        ),
        PolicyContext(
            customer=_customer(),
            order=_order(),
            recent_refund_count=2,
            evaluated_at=NOW,
        ),
    )
    assert decision.outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert set(decision.reason_codes) == {
        ReasonCode.REFUND_ABOVE_AUTO_LIMIT,
        ReasonCode.REPEATED_REFUND_RISK,
    }


def test_missing_order_and_missing_customer_are_rejected():
    engine = PolicyEngine()
    missing_order = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-MISSING",
            refund_amount=Decimal("500.00"),
        ),
        PolicyContext(customer=_customer(), order=None, evaluated_at=NOW),
    )
    assert missing_order.outcome == PolicyOutcome.REJECT
    assert missing_order.reason_codes == [ReasonCode.ORDER_NOT_FOUND]

    missing_customer = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-missing",
            order_number="AC-1001",
            refund_amount=Decimal("500.00"),
        ),
        PolicyContext(customer=None, order=_order(), evaluated_at=NOW),
    )
    assert missing_customer.outcome == PolicyOutcome.REJECT
    assert missing_customer.reason_codes == [ReasonCode.CUSTOMER_NOT_FOUND]


@pytest.mark.parametrize(
    "bad_amount,expected_code",
    [
        (None, ReasonCode.INVALID_REFUND_AMOUNT),
        (Decimal("0.00"), ReasonCode.INVALID_REFUND_AMOUNT),
        (Decimal("-50.00"), ReasonCode.INVALID_REFUND_AMOUNT),
        (Decimal("3000.00"), ReasonCode.REFUND_EXCEEDS_ORDER_AMOUNT),
    ],
)
def test_invalid_refund_amounts_are_rejected(bad_amount, expected_code):
    engine = PolicyEngine()
    decision = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=bad_amount,
        ),
        PolicyContext(customer=_customer(), order=_order(), evaluated_at=NOW),
    )
    assert decision.outcome == PolicyOutcome.REJECT
    assert expected_code in decision.reason_codes


def test_inconsistent_order_state_and_timestamps_handled_safely():
    engine = PolicyEngine()
    missing_ts = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("500.00"),
        ),
        PolicyContext(
            customer=_customer(),
            order=_order(delivered_at=None),
            evaluated_at=NOW,
        ),
    )
    assert missing_ts.outcome == PolicyOutcome.REJECT
    assert missing_ts.reason_codes == [ReasonCode.MISSING_DELIVERY_TIMESTAMP]

    future_ts = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("500.00"),
        ),
        PolicyContext(
            customer=_customer(),
            order=_order(delivered_at=NOW + timedelta(hours=1)),
            evaluated_at=NOW,
        ),
    )
    assert future_ts.outcome == PolicyOutcome.REJECT
    assert future_ts.reason_codes == [ReasonCode.INVALID_TIMESTAMP]

    naive_sqlite_dt = (NOW - timedelta(days=1)).replace(tzinfo=None)
    naive_handled = engine.evaluate(
        ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-1",
            order_number="AC-1001",
            refund_amount=Decimal("500.00"),
        ),
        PolicyContext(
            customer=_customer(),
            order=_order(delivered_at=naive_sqlite_dt),
            evaluated_at=NOW,
        ),
    )
    assert naive_handled.outcome == PolicyOutcome.ALLOW


def test_order_status_eligibility_checks():
    engine = PolicyEngine()
    for bad_status, expected_code in [
        ("placed", ReasonCode.ORDER_NOT_DELIVERED),
        ("shipped", ReasonCode.ORDER_NOT_DELIVERED),
        ("cancelled", ReasonCode.ORDER_ALREADY_CANCELLED),
        ("refunded", ReasonCode.ORDER_ALREADY_REFUNDED),
    ]:
        decision = engine.evaluate(
            ProposedAction(
                action_type=ActionType.REFUND,
                customer_id="cust-1",
                order_number="AC-1001",
                refund_amount=Decimal("500.00"),
            ),
            PolicyContext(
                customer=_customer(),
                order=_order(status=bad_status),
                evaluated_at=NOW,
            ),
        )
        assert decision.outcome == PolicyOutcome.REJECT
        assert decision.reason_codes == [expected_code]


def test_eligible_subscription_cancellation_is_allowed():
    engine = PolicyEngine()
    decision = engine.evaluate(
        ProposedAction(
            action_type=ActionType.SUBSCRIPTION_CANCELLATION,
            customer_id="cust-1",
            subscription_number="SUB-1001",
        ),
        PolicyContext(
            customer=_customer(),
            subscription=_subscription(status="active"),
            evaluated_at=NOW,
        ),
    )
    assert decision.outcome == PolicyOutcome.ALLOW
    assert decision.requires_human_approval is False
    assert decision.reason_codes == [ReasonCode.AUTO_CANCELLATION_ELIGIBLE]


def test_unauthorized_and_wrong_owner_subscription_cancellations_are_rejected():
    engine = PolicyEngine()
    unauthenticated = engine.evaluate(
        ProposedAction(
            action_type=ActionType.SUBSCRIPTION_CANCELLATION,
            customer_id="cust-1",
            subscription_number="SUB-1001",
            actor=PolicyActor(role=ActorRole.ANONYMOUS, is_authenticated=False),
        ),
        PolicyContext(
            customer=_customer(),
            subscription=_subscription(),
            evaluated_at=NOW,
        ),
    )
    assert unauthenticated.outcome == PolicyOutcome.REJECT
    assert unauthenticated.reason_codes == [ReasonCode.UNAUTHORIZED_REQUEST]

    wrong_actor = engine.evaluate(
        ProposedAction(
            action_type=ActionType.SUBSCRIPTION_CANCELLATION,
            customer_id="cust-1",
            subscription_number="SUB-1001",
            actor=PolicyActor(role=ActorRole.CUSTOMER, actor_id="cust-2"),
        ),
        PolicyContext(
            customer=_customer(),
            subscription=_subscription(),
            evaluated_at=NOW,
        ),
    )
    assert wrong_actor.outcome == PolicyOutcome.REJECT
    assert wrong_actor.reason_codes == [ReasonCode.UNAUTHORIZED_REQUEST]

    wrong_owner = engine.evaluate(
        ProposedAction(
            action_type=ActionType.SUBSCRIPTION_CANCELLATION,
            customer_id="cust-1",
            subscription_number="SUB-1001",
        ),
        PolicyContext(
            customer=_customer("cust-1"),
            subscription=_subscription(customer_id="cust-2"),
            evaluated_at=NOW,
        ),
    )
    assert wrong_owner.outcome == PolicyOutcome.REJECT
    assert wrong_owner.reason_codes == [ReasonCode.OWNERSHIP_MISMATCH]


def test_already_cancelled_and_immediate_high_value_subscription_rules():
    engine = PolicyEngine()
    already_cancelled = engine.evaluate(
        ProposedAction(
            action_type=ActionType.SUBSCRIPTION_CANCELLATION,
            customer_id="cust-1",
            subscription_number="SUB-1001",
        ),
        PolicyContext(
            customer=_customer(),
            subscription=_subscription(status="cancelled"),
            evaluated_at=NOW,
        ),
    )
    assert already_cancelled.outcome == PolicyOutcome.REJECT
    assert already_cancelled.reason_codes == [ReasonCode.SUBSCRIPTION_ALREADY_CANCELLED]

    immediate_high_value = engine.evaluate(
        ProposedAction(
            action_type=ActionType.SUBSCRIPTION_CANCELLATION,
            customer_id="cust-1",
            subscription_number="SUB-1001",
            immediate=True,
        ),
        PolicyContext(
            customer=_customer(),
            subscription=_subscription(amount=Decimal("4999.00"), status="active"),
            evaluated_at=NOW,
        ),
    )
    assert immediate_high_value.outcome == PolicyOutcome.REQUIRE_APPROVAL
    assert immediate_high_value.reason_codes == [
        ReasonCode.IMMEDIATE_HIGH_VALUE_CANCELLATION
    ]
