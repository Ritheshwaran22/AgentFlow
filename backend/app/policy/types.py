from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class ActionType(str, Enum):
    REFUND = "refund"
    SUBSCRIPTION_CANCELLATION = "subscription_cancellation"


class PolicyOutcome(str, Enum):
    ALLOW = "ALLOW"
    REQUIRE_APPROVAL = "REQUIRE_APPROVAL"
    REJECT = "REJECT"


class ActorRole(str, Enum):
    CUSTOMER = "customer"
    SUPPORT_AGENT = "support_agent"
    ADMIN = "admin"
    ANONYMOUS = "anonymous"


class ReasonCode(str, Enum):
    CUSTOMER_NOT_FOUND = "CUSTOMER_NOT_FOUND"
    ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
    SUBSCRIPTION_NOT_FOUND = "SUBSCRIPTION_NOT_FOUND"
    OWNERSHIP_MISMATCH = "OWNERSHIP_MISMATCH"
    UNAUTHORIZED_REQUEST = "UNAUTHORIZED_REQUEST"
    INVALID_ACTION_INPUT = "INVALID_ACTION_INPUT"
    INVALID_REFUND_AMOUNT = "INVALID_REFUND_AMOUNT"
    REFUND_EXCEEDS_ORDER_AMOUNT = "REFUND_EXCEEDS_ORDER_AMOUNT"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    NON_INR_CURRENCY = "NON_INR_CURRENCY"
    ORDER_NOT_DELIVERED = "ORDER_NOT_DELIVERED"
    ORDER_ALREADY_CANCELLED = "ORDER_ALREADY_CANCELLED"
    ORDER_ALREADY_REFUNDED = "ORDER_ALREADY_REFUNDED"
    MISSING_DELIVERY_TIMESTAMP = "MISSING_DELIVERY_TIMESTAMP"
    INVALID_TIMESTAMP = "INVALID_TIMESTAMP"
    RETURN_WINDOW_EXPIRED = "RETURN_WINDOW_EXPIRED"
    REFUND_ABOVE_AUTO_LIMIT = "REFUND_ABOVE_AUTO_LIMIT"
    REPEATED_REFUND_RISK = "REPEATED_REFUND_RISK"
    SUBSCRIPTION_ALREADY_CANCELLED = "SUBSCRIPTION_ALREADY_CANCELLED"
    SUBSCRIPTION_NOT_CANCELLABLE = "SUBSCRIPTION_NOT_CANCELLABLE"
    IMMEDIATE_HIGH_VALUE_CANCELLATION = "IMMEDIATE_HIGH_VALUE_CANCELLATION"
    AUTO_REFUND_ELIGIBLE = "AUTO_REFUND_ELIGIBLE"
    AUTO_CANCELLATION_ELIGIBLE = "AUTO_CANCELLATION_ELIGIBLE"


class PolicyConfig(BaseModel):
    """Immutable deterministic thresholds governing policy evaluation."""

    model_config = ConfigDict(frozen=True)

    auto_refund_limit_inr: Decimal = Decimal("1500.00")
    return_window_days: int = 7
    repeated_refund_threshold: int = 2
    repeated_refund_lookback_days: int = 30
    supported_auto_currency: str = "INR"


class PolicyActor(BaseModel):
    """Caller identity and role used for authorization checks."""

    role: ActorRole = ActorRole.CUSTOMER
    actor_id: str | None = None
    is_authenticated: bool = True


class CustomerSnapshot(BaseModel):
    """Immutable customer facts supplied to the policy engine."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str


class OrderSnapshot(BaseModel):
    """Immutable order facts supplied to the policy engine."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    order_number: str
    customer_id: str
    amount: Decimal
    currency: str
    status: str
    delivered_at: datetime | None = None
    created_at: datetime | None = None


class SubscriptionSnapshot(BaseModel):
    """Immutable subscription facts supplied to the policy engine."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    subscription_number: str
    customer_id: str
    plan_name: str
    amount: Decimal
    currency: str
    status: str
    cancel_at_period_end: bool = False
    current_period_end: datetime | None = None


class ProposedAction(BaseModel):
    """Normalized operation proposal evaluated by the policy engine."""

    action_type: ActionType
    customer_id: str
    order_id: str | None = None
    order_number: str | None = None
    refund_amount: Decimal | None = None
    currency: str | None = None
    subscription_id: str | None = None
    subscription_number: str | None = None
    immediate: bool = False
    reason: str | None = None
    actor: PolicyActor = Field(default_factory=PolicyActor)


class PolicyContext(BaseModel):
    """Read-only state context retrieved before running deterministic policy rules."""

    customer: CustomerSnapshot | None = None
    order: OrderSnapshot | None = None
    subscription: SubscriptionSnapshot | None = None
    recent_refund_count: int = 0
    prior_refund_timestamps: list[datetime] = Field(default_factory=list)
    target_conflict: bool = False
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RuleFinding(BaseModel):
    """Single rule evaluation output."""

    outcome: PolicyOutcome
    reason_code: ReasonCode
    message: str


class PolicyDecision(BaseModel):
    """Structured, machine-readable and human-explainable policy decision."""

    outcome: PolicyOutcome
    action_type: ActionType
    reason_codes: list[ReasonCode]
    explanation: str
    evaluated_at: datetime
    requires_human_approval: bool
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
