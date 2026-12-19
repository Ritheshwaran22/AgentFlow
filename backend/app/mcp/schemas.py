from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class GetCustomerOrdersInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: str = Field(min_length=1, max_length=64)


class GetOrderDetailsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: str = Field(min_length=1, max_length=64)
    order_number: str = Field(min_length=1, max_length=32)


class GetSubscriptionDetailsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: str = Field(min_length=1, max_length=64)
    subscription_number: str = Field(min_length=1, max_length=32)


class GetRefundHistoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: str = Field(min_length=1, max_length=64)
    lookback_days: int = Field(default=30, ge=1, le=365)


class ExecuteRefundInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread_id: str = Field(min_length=1, max_length=100)
    customer_id: str = Field(min_length=1, max_length=64)
    order_number: str = Field(min_length=1, max_length=32)
    refund_amount: Decimal
    currency: str | None = None
    reason: str | None = Field(default=None, max_length=255)
    policy_decision: dict[str, Any]
    approval_status: str = "not_required"
    approval_reviewer: str | None = None
    approval_proof: str | None = None
    evaluated_at: str | None = None


class CancelSubscriptionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread_id: str = Field(min_length=1, max_length=100)
    customer_id: str = Field(min_length=1, max_length=64)
    subscription_number: str = Field(min_length=1, max_length=32)
    immediate: bool = False
    reason: str | None = Field(default=None, max_length=255)
    policy_decision: dict[str, Any]
    approval_status: str = "not_required"
    approval_reviewer: str | None = None
    approval_proof: str | None = None
    evaluated_at: str | None = None


class OrderSummary(BaseModel):
    """Non-sensitive order projection returned by MCP read tools."""

    id: str
    order_number: str
    customer_id: str
    item_name: str
    amount: str
    currency: str
    status: str
    delivered_at: datetime | None = None
    created_at: datetime | None = None


class SubscriptionSummary(BaseModel):
    """Non-sensitive subscription projection returned by MCP read tools."""

    id: str
    subscription_number: str
    customer_id: str
    plan_name: str
    amount: str
    currency: str
    status: str
    cancel_at_period_end: bool
    current_period_end: datetime | None = None


class RefundSummary(BaseModel):
    """Non-sensitive refund history projection returned by MCP read tools."""

    id: str
    order_id: str
    customer_id: str
    amount: str
    currency: str
    status: str
    created_at: datetime


class CustomerOrdersOutput(BaseModel):
    customer_exists: bool
    orders: list[OrderSummary] = Field(default_factory=list)
    error: str | None = None


class OrderDetailsOutput(BaseModel):
    found: bool
    ownership_mismatch: bool = False
    order: OrderSummary | None = None
    error: str | None = None


class SubscriptionDetailsOutput(BaseModel):
    found: bool
    ownership_mismatch: bool = False
    subscription: SubscriptionSummary | None = None
    error: str | None = None


class RefundHistoryOutput(BaseModel):
    customer_exists: bool
    refunds: list[RefundSummary] = Field(default_factory=list)
    recent_refund_count: int = 0
    error: str | None = None
