from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.order import OrderStatus


class OrderCreate(BaseModel):
    order_number: str = Field(min_length=3, max_length=32)
    customer_id: str
    item_name: str = Field(min_length=1, max_length=160)
    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    status: OrderStatus = Field(default=OrderStatus.PLACED)
    delivered_at: datetime | None = None


class OrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    order_number: str
    customer_id: str
    item_name: str
    amount: Decimal
    currency: str
    status: OrderStatus
    delivered_at: datetime | None
    created_at: datetime
