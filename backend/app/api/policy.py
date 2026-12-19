from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthPrincipal,
    assert_customer_access,
    require_caller_principal,
    resolve_reviewer_from_request,
)
from app.db.session import get_db
from app.models.order import Order
from app.models.subscription import Subscription
from app.policy.types import ActorRole, PolicyActor, PolicyDecision
from app.schemas.policy import PolicyEvaluateRequest
from app.services.policy_service import evaluate_proposed_action

router = APIRouter(prefix="/policy", tags=["policy"])


def _enforce_customer_resource_ownership(
    db: Session, *, customer_id: str, payload: PolicyEvaluateRequest
) -> None:
    """Block customers from probing orders or subscriptions belonging to another customer."""
    if payload.order_id:
        order_by_id = db.get(Order, payload.order_id)
        if order_by_id is not None and order_by_id.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: caller cannot access another customer's order.",
            )
    if payload.order_number:
        order_by_num = db.scalar(
            select(Order).where(Order.order_number == payload.order_number)
        )
        if order_by_num is not None and order_by_num.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: caller cannot access another customer's order.",
            )
    if payload.subscription_id:
        sub_by_id = db.get(Subscription, payload.subscription_id)
        if sub_by_id is not None and sub_by_id.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: caller cannot access another customer's subscription.",
            )
    if payload.subscription_number:
        sub_by_num = db.scalar(
            select(Subscription).where(
                Subscription.subscription_number == payload.subscription_number
            )
        )
        if sub_by_num is not None and sub_by_num.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: caller cannot access another customer's subscription.",
            )


@router.post("/evaluate", response_model=PolicyDecision, summary="Evaluate an operation against policy")
def evaluate_policy(
    request: Request,
    payload: PolicyEvaluateRequest,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
    authorization: Annotated[str | None, Header()] = None,
    x_reviewer_token: Annotated[str | None, Header(alias="X-Reviewer-Token")] = None,
) -> PolicyDecision:
    """Evaluate a proposed refund or subscription cancellation using verified caller identity."""
    effective_principal = principal
    if principal.auth_method == "dev_anonymous" and x_reviewer_token:
        reviewer = resolve_reviewer_from_request(
            request, authorization, x_reviewer_token, db=db
        )
        effective_principal = AuthPrincipal(
            subject=reviewer.reviewer_id,
            role=reviewer.role,
            reviewer_id=reviewer.reviewer_id,
            auth_method=reviewer.auth_method,
        )

    if effective_principal.auth_method == "dev_anonymous":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to evaluate policy decisions.",
        )

    assert_customer_access(effective_principal, payload.customer_id)

    if effective_principal.role == "customer":
        if not effective_principal.customer_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authenticated customer identity required.",
            )
        _enforce_customer_resource_ownership(
            db, customer_id=effective_principal.customer_id, payload=payload
        )
        trusted_actor = PolicyActor(
            role=ActorRole.CUSTOMER,
            actor_id=effective_principal.customer_id,
            is_authenticated=True,
        )
    else:
        actor_role = (
            ActorRole.ADMIN
            if effective_principal.role == "admin"
            else ActorRole.SUPPORT_AGENT
        )
        trusted_actor = PolicyActor(
            role=actor_role,
            actor_id=effective_principal.reviewer_id or effective_principal.subject,
            is_authenticated=True,
        )

    proposed = payload.to_proposed_action().model_copy(update={"actor": trusted_actor})
    return evaluate_proposed_action(db, proposed)
