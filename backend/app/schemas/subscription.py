from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.subscription import SubscriptionStatus


class SubscriptionCreate(BaseModel):
    subscription_number: str = Field(min_length=3, max_length=32)
    customer_id: str
    plan_name: str = Field(min_length=2, max_length=120)
    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    status: SubscriptionStatus = Field(default=SubscriptionStatus.ACTIVE)
    current_period_end: datetime | None = None


class SubscriptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    subscription_number: str
    customer_id: str
    plan_name: str
    amount: Decimal
    currency: str
    status: SubscriptionStatus
    cancel_at_period_end: bool
    current_period_end: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
