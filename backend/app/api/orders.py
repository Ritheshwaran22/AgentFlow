from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthPrincipal,
    assert_customer_access,
    require_caller_principal,
)
from app.db.session import get_db
from app.models.customer import Customer
from app.models.order import Order
from app.schemas.order import OrderCreate, OrderRead

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreate,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
) -> Order:
    assert_customer_access(principal, payload.customer_id)
    if db.get(Customer, payload.customer_id) is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    order = Order(
        order_number=payload.order_number,
        customer_id=payload.customer_id,
        item_name=payload.item_name,
        amount=payload.amount,
        currency=payload.currency.upper(),
        status=payload.status,
        delivered_at=payload.delivered_at,
    )
    db.add(order)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="An order with this order number already exists"
        ) from exc
    db.refresh(order)
    return order


@router.get("", response_model=list[OrderRead])
def list_orders(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
    customer_id: str | None = None,
) -> list[Order]:
    statement = select(Order).order_by(Order.created_at.desc())
    if principal.role == "customer" and principal.customer_id is not None:
        if customer_id and customer_id != principal.customer_id:
            raise HTTPException(
                status_code=403,
                detail="Access denied: caller cannot access another customer's orders.",
            )
        statement = statement.where(Order.customer_id == principal.customer_id)
    elif customer_id:
        statement = statement.where(Order.customer_id == customer_id)
    return list(db.scalars(statement).all())


@router.get("/{order_number}", response_model=OrderRead)
def get_order(
    order_number: str,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
) -> Order:
    order = db.scalar(select(Order).where(Order.order_number == order_number))
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    assert_customer_access(principal, order.customer_id)
    return order
