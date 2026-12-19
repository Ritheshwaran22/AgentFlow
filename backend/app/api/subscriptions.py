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
from app.models.subscription import Subscription
from app.schemas.subscription import SubscriptionCreate, SubscriptionRead

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.post("", response_model=SubscriptionRead, status_code=status.HTTP_201_CREATED)
def create_subscription(
    payload: SubscriptionCreate,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
) -> Subscription:
    assert_customer_access(principal, payload.customer_id)
    if db.get(Customer, payload.customer_id) is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    subscription = Subscription(
        subscription_number=payload.subscription_number,
        customer_id=payload.customer_id,
        plan_name=payload.plan_name,
        amount=payload.amount,
        currency=payload.currency.upper(),
        status=payload.status,
        current_period_end=payload.current_period_end,
    )
    db.add(subscription)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A subscription with this subscription number already exists",
        ) from exc
    db.refresh(subscription)
    return subscription


@router.get("", response_model=list[SubscriptionRead])
def list_subscriptions(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
    customer_id: str | None = None,
) -> list[Subscription]:
    statement = select(Subscription).order_by(Subscription.created_at.desc())
    if principal.role == "customer" and principal.customer_id is not None:
        if customer_id and customer_id != principal.customer_id:
            raise HTTPException(
                status_code=403,
                detail="Access denied: caller cannot access another customer's subscriptions.",
            )
        statement = statement.where(Subscription.customer_id == principal.customer_id)
    elif customer_id:
        statement = statement.where(Subscription.customer_id == customer_id)
    return list(db.scalars(statement).all())


@router.get("/{subscription_number}", response_model=SubscriptionRead)
def get_subscription(
    subscription_number: str,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
) -> Subscription:
    subscription = db.scalar(
        select(Subscription).where(
            Subscription.subscription_number == subscription_number
        )
    )
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found")
    assert_customer_access(principal, subscription.customer_id)
    return subscription
