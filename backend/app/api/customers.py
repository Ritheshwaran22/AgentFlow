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
from app.core.config import settings
from app.db.session import get_db
from app.models.customer import Customer
from app.schemas.customer import CustomerCreate, CustomerRead

router = APIRouter(prefix="/customers", tags=["customers"])


@router.post("", response_model=CustomerRead, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
) -> Customer:
    if settings.public_demo_mode and principal.role == "customer":
        raise HTTPException(
            status_code=403,
            detail="Arbitrary customer creation is disabled in public demo mode; launch an isolated demo session instead.",
        )

    # In authenticated OIDC/JWT customer sessions, pin created customer ID to verified token customer_id if provided.
    if principal.auth_method == "oidc_jwt" and principal.role == "customer":
        customer_id = principal.customer_id
        if customer_id and db.get(Customer, customer_id) is not None:
            raise HTTPException(
                status_code=409, detail="Customer profile already exists for this identity"
            )
        customer = Customer(
            id=customer_id,
            full_name=payload.full_name,
            email=str(payload.email).lower(),
        )
    else:
        customer = Customer(full_name=payload.full_name, email=str(payload.email).lower())

    db.add(customer)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="A customer with this email already exists"
        ) from exc
    db.refresh(customer)
    return customer


@router.get("", response_model=list[CustomerRead])
def list_customers(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
) -> list[Customer]:
    statement = select(Customer).order_by(Customer.created_at.desc())
    if principal.role == "customer" and principal.customer_id is not None:
        statement = statement.where(Customer.id == principal.customer_id)
    return list(db.scalars(statement).all())


@router.get("/{customer_id}", response_model=CustomerRead)
def get_customer(
    customer_id: str,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
) -> Customer:
    assert_customer_access(principal, customer_id)
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer
