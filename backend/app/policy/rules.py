from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.policy.types import (
    ActorRole,
    PolicyConfig,
    PolicyContext,
    PolicyOutcome,
    ProposedAction,
    ReasonCode,
    RuleFinding,
)


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive or offset-aware datetimes into UTC.

    SQLite strips timezone info on read; naive timestamps from storage are treated as UTC.
    """
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_utc_iso(value: str | datetime) -> datetime:
    """Parse an ISO-8601 timestamp (including trailing 'Z' on Python 3.10) into UTC."""
    if isinstance(value, datetime):
        return ensure_utc(value)
    normalized = f"{value[:-1]}+00:00" if value.endswith("Z") else value
    return ensure_utc(datetime.fromisoformat(normalized))


def count_recent_refunds(
    context: PolicyContext, now_utc: datetime, config: PolicyConfig
) -> int:
    """Compute recent refund count within the configured lookback window."""
    if context.prior_refund_timestamps:
        window_start = now_utc - timedelta(days=config.repeated_refund_lookback_days)
        timestamp_count = sum(
            1
            for ts in context.prior_refund_timestamps
            if window_start <= ensure_utc(ts) <= now_utc
        )
        return max(context.recent_refund_count, timestamp_count)
    return max(0, context.recent_refund_count)


def evaluate_actor_authorization(action: ProposedAction) -> RuleFinding | None:
    """Verify the caller is authenticated and authorized to act for customer_id."""
    actor = action.actor
    if not actor.is_authenticated or actor.role == ActorRole.ANONYMOUS:
        return RuleFinding(
            outcome=PolicyOutcome.REJECT,
            reason_code=ReasonCode.UNAUTHORIZED_REQUEST,
            message="Request must be initiated by an authenticated actor.",
        )

    if (
        actor.role == ActorRole.CUSTOMER
        and actor.actor_id is not None
        and actor.actor_id != action.customer_id
    ):
        return RuleFinding(
            outcome=PolicyOutcome.REJECT,
            reason_code=ReasonCode.UNAUTHORIZED_REQUEST,
            message="Customer actor is not authorized to operate on another customer's account.",
        )
    return None


def evaluate_customer_presence(
    action: ProposedAction, context: PolicyContext
) -> RuleFinding | None:
    """Verify the target customer identifier is non-empty and exists."""
    if not action.customer_id or not action.customer_id.strip():
        return RuleFinding(
            outcome=PolicyOutcome.REJECT,
            reason_code=ReasonCode.INVALID_ACTION_INPUT,
            message="A valid customer_id is required for policy evaluation.",
        )
    if context.customer is None or context.customer.id != action.customer_id:
        return RuleFinding(
            outcome=PolicyOutcome.REJECT,
            reason_code=ReasonCode.CUSTOMER_NOT_FOUND,
            message=f"Customer '{action.customer_id}' was not found.",
        )
    return None


def evaluate_refund_rules(
    action: ProposedAction,
    context: PolicyContext,
    config: PolicyConfig,
    now_utc: datetime,
) -> tuple[list[RuleFinding], dict[str, str | int | float | bool | None]]:
    """Evaluate all deterministic rules for a proposed refund operation."""
    findings: list[RuleFinding] = []
    metadata: dict[str, str | int | float | bool | None] = {
        "auto_refund_limit_inr": str(config.auto_refund_limit_inr),
        "return_window_days": config.return_window_days,
    }

    if context.target_conflict or (not action.order_id and not action.order_number):
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.INVALID_ACTION_INPUT,
                message="Specify a single valid order_id or order_number for refund evaluation.",
            )
        )
        return findings, metadata

    order = context.order
    if order is None:
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.ORDER_NOT_FOUND,
                message="Target order was not found.",
            )
        )
        return findings, metadata

    if order.customer_id != action.customer_id:
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.OWNERSHIP_MISMATCH,
                message="Order does not belong to the specified customer.",
            )
        )
        return findings, metadata

    metadata["order_id"] = order.id
    metadata["order_number"] = order.order_number
    metadata["order_amount"] = str(order.amount)
    metadata["order_currency"] = order.currency

    # Validate refund amount
    amount = action.refund_amount
    if amount is None or not amount.is_finite() or amount <= Decimal(0):
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.INVALID_REFUND_AMOUNT,
                message="Refund amount must be a positive finite number.",
            )
        )
    elif order.amount <= Decimal(0):
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.INVALID_ACTION_INPUT,
                message="Order amount is invalid for refund processing.",
            )
        )
    elif amount > order.amount:
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.REFUND_EXCEEDS_ORDER_AMOUNT,
                message=f"Requested refund ({amount}) exceeds order amount ({order.amount}).",
            )
        )

    # Validate currency consistency
    order_currency = (order.currency or "").strip().upper()
    if len(order_currency) != 3:
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.INVALID_ACTION_INPUT,
                message="Order currency is missing or invalid.",
            )
        )
    elif action.currency is not None and action.currency.strip().upper() != order_currency:
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.CURRENCY_MISMATCH,
                message=(
                    f"Requested refund currency '{action.currency.strip().upper()}' "
                    f"does not match order currency '{order_currency}'."
                ),
            )
        )

    # Validate order status and 7-day return window
    order_status = str(order.status).lower()
    metadata["order_status"] = order_status
    if order_status == "refunded":
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.ORDER_ALREADY_REFUNDED,
                message=f"Order '{order.order_number}' has already been refunded.",
            )
        )
    elif order_status == "cancelled":
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.ORDER_ALREADY_CANCELLED,
                message=f"Order '{order.order_number}' is cancelled and ineligible for refund.",
            )
        )
    elif order_status != "delivered":
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.ORDER_NOT_DELIVERED,
                message=(
                    f"Order '{order.order_number}' has status '{order_status}' and must be "
                    "delivered before a return-window refund can be evaluated."
                ),
            )
        )
    else:
        if order.delivered_at is None:
            findings.append(
                RuleFinding(
                    outcome=PolicyOutcome.REJECT,
                    reason_code=ReasonCode.MISSING_DELIVERY_TIMESTAMP,
                    message="Delivered order is missing a delivery timestamp.",
                )
            )
        else:
            delivered_utc = ensure_utc(order.delivered_at)
            if delivered_utc > now_utc:
                findings.append(
                    RuleFinding(
                        outcome=PolicyOutcome.REJECT,
                        reason_code=ReasonCode.INVALID_TIMESTAMP,
                        message="Order delivery timestamp cannot be in the future.",
                    )
                )
            else:
                elapsed = now_utc - delivered_utc
                elapsed_days = round(elapsed.total_seconds() / 86400, 2)
                metadata["days_since_delivery"] = elapsed_days
                if elapsed > timedelta(days=config.return_window_days):
                    findings.append(
                        RuleFinding(
                            outcome=PolicyOutcome.REJECT,
                            reason_code=ReasonCode.RETURN_WINDOW_EXPIRED,
                            message=(
                                f"Order '{order.order_number}' was delivered {elapsed_days} days ago, "
                                f"outside the {config.return_window_days}-day return window."
                            ),
                        )
                    )

    # Approval / risk checks (only affect outcome if no REJECT rule fired)
    auto_currency = config.supported_auto_currency.upper()
    if len(order_currency) == 3 and order_currency != auto_currency:
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REQUIRE_APPROVAL,
                reason_code=ReasonCode.NON_INR_CURRENCY,
                message=(
                    f"Order currency '{order_currency}' requires human review because automatic "
                    f"refund limits only apply to {auto_currency}."
                ),
            )
        )
    elif (
        amount is not None
        and amount.is_finite()
        and amount > config.auto_refund_limit_inr
    ):
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REQUIRE_APPROVAL,
                reason_code=ReasonCode.REFUND_ABOVE_AUTO_LIMIT,
                message=(
                    f"Refund amount ₹{amount} exceeds the automatic refund limit of "
                    f"₹{config.auto_refund_limit_inr} and requires human approval."
                ),
            )
        )

    recent_refunds = count_recent_refunds(context, now_utc, config)
    metadata["recent_refund_count"] = recent_refunds
    metadata["repeated_refund_threshold"] = config.repeated_refund_threshold
    if recent_refunds >= config.repeated_refund_threshold:
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REQUIRE_APPROVAL,
                reason_code=ReasonCode.REPEATED_REFUND_RISK,
                message=(
                    f"Customer has {recent_refunds} prior refunds in the last "
                    f"{config.repeated_refund_lookback_days} days "
                    f"(threshold: {config.repeated_refund_threshold}), triggering risk review."
                ),
            )
        )

    return findings, metadata


def evaluate_subscription_cancellation_rules(
    action: ProposedAction,
    context: PolicyContext,
    config: PolicyConfig,
) -> tuple[list[RuleFinding], dict[str, str | int | float | bool | None]]:
    """Evaluate all deterministic rules for a subscription cancellation request."""
    findings: list[RuleFinding] = []
    metadata: dict[str, str | int | float | bool | None] = {
        "immediate": action.immediate,
    }

    if context.target_conflict or (
        not action.subscription_id and not action.subscription_number
    ):
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.INVALID_ACTION_INPUT,
                message=(
                    "Specify a single valid subscription_id or subscription_number "
                    "for cancellation evaluation."
                ),
            )
        )
        return findings, metadata

    subscription = context.subscription
    if subscription is None:
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.SUBSCRIPTION_NOT_FOUND,
                message="Target subscription was not found.",
            )
        )
        return findings, metadata

    if subscription.customer_id != action.customer_id:
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.OWNERSHIP_MISMATCH,
                message="Subscription does not belong to the specified customer.",
            )
        )
        return findings, metadata

    metadata["subscription_id"] = subscription.id
    metadata["subscription_number"] = subscription.subscription_number
    metadata["plan_name"] = subscription.plan_name

    sub_status = str(subscription.status).lower()
    metadata["subscription_status"] = sub_status
    if sub_status == "cancelled":
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.SUBSCRIPTION_ALREADY_CANCELLED,
                message=f"Subscription '{subscription.subscription_number}' is already cancelled.",
            )
        )
    elif sub_status not in ("active", "paused"):
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REJECT,
                reason_code=ReasonCode.SUBSCRIPTION_NOT_CANCELLABLE,
                message=(
                    f"Subscription '{subscription.subscription_number}' has status '{sub_status}' "
                    "and cannot be cancelled."
                ),
            )
        )

    sub_currency = (subscription.currency or "").strip().upper()
    if action.immediate and (
        sub_currency != config.supported_auto_currency.upper()
        or subscription.amount > config.auto_refund_limit_inr
    ):
        findings.append(
            RuleFinding(
                outcome=PolicyOutcome.REQUIRE_APPROVAL,
                reason_code=ReasonCode.IMMEDIATE_HIGH_VALUE_CANCELLATION,
                message=(
                    "Immediate cancellation of a high-value or non-INR subscription "
                    "requires human approval."
                ),
            )
        )

    return findings, metadata
