from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.agent import get_agent_service
from app.core.auth import (
    AuthPrincipal,
    _is_jwt_like,
    authenticate_reviewer_token,
    create_session_cookie_token,
    is_session_revoked,
    require_caller_principal,
    resolve_csrf_token_for_login,
    revoke_session,
    set_session_cookies,
    verify_csrf_for_cookie_request,
    verify_oidc_jwt,
    verify_session_cookie_token,
)
from app.core.config import settings
from app.db.seed_demo import (
    DemoPersona,
    create_isolated_demo_customer_bundle,
    reset_visitor_demo_sandbox,
)
from app.db.session import get_db
from app.models.customer import Customer
from app.services.agent_service import AgentOrchestrationService

router = APIRouter(prefix="/auth", tags=["auth"])


class ReviewerLoginRequest(BaseModel):
    token: str = Field(min_length=1, max_length=4096)


class CustomerLoginRequest(BaseModel):
    token: str | None = Field(default=None, max_length=4096)
    customer_id: str | None = Field(default=None, max_length=64)


class DemoSessionRequest(BaseModel):
    persona: DemoPersona = "ananya"


class ReviewerSessionInfo(BaseModel):
    authenticated: bool
    reviewer_id: str
    role: Literal["reviewer", "admin"]
    auth_method: str
    expires_at: datetime


class CustomerSessionInfo(BaseModel):
    authenticated: bool
    customer_id: str
    role: Literal["customer"]
    auth_method: str
    expires_at: datetime


class LoginSessionResponse(BaseModel):
    authenticated: bool
    role: Literal["customer", "reviewer", "admin"]
    customer_id: str | None = None
    reviewer_id: str | None = None
    auth_method: str
    expires_at: datetime
    csrf_token: str


class SessionStatusResponse(BaseModel):
    auth_mode: str
    public_demo_mode: bool = False
    customer: CustomerSessionInfo | None = None
    reviewer: ReviewerSessionInfo | None = None
    csrf_token: str | None = None


@router.post(
    "/reviewer/login",
    response_model=LoginSessionResponse,
    summary="Exchange a reviewer token or OIDC JWT for an HttpOnly session cookie + CSRF token",
)
def reviewer_login(
    payload: ReviewerLoginRequest,
    request: Request,
    response: Response,
) -> LoginSessionResponse:
    principal = authenticate_reviewer_token(payload.token)
    csrf_token = resolve_csrf_token_for_login(request)
    cookie_value, exp_ts = create_session_cookie_token(
        kind="reviewer",
        subject=principal.subject or principal.reviewer_id,
        role=principal.role,
        reviewer_id=principal.reviewer_id,
        origin_auth_method=principal.auth_method,
        csrf_token=csrf_token,
        token_exp=principal.token_exp,
    )
    set_session_cookies(
        response,
        cookie_name=settings.cookie_reviewer_name,
        session_token=cookie_value,
        csrf_token=csrf_token,
        exp_ts=exp_ts,
    )
    return LoginSessionResponse(
        authenticated=True,
        role=principal.role,
        reviewer_id=principal.reviewer_id,
        auth_method="cookie_session",
        expires_at=datetime.fromtimestamp(exp_ts, tz=timezone.utc),
        csrf_token=csrf_token,
    )


@router.post(
    "/reviewer/logout",
    summary="Invalidate and server-side revoke the HttpOnly reviewer session cookie",
)
def reviewer_logout(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, bool]:
    raw_cookie = request.cookies.get(settings.cookie_reviewer_name)
    if raw_cookie:
        try:
            claims = verify_session_cookie_token(raw_cookie, expected_kind="reviewer")
            verify_csrf_for_cookie_request(request, claims)
            revoke_session(
                db,
                sid=str(claims.get("sid") or ""),
                kind="reviewer",
                expires_at=int(claims["exp"]),
            )
        except HTTPException as exc:
            if exc.status_code == 403:
                raise
    response.delete_cookie(
        key=settings.cookie_reviewer_name,
        path="/",
        secure=settings.effective_cookie_secure,
        samesite=settings.cookie_samesite.strip().lower(),  # type: ignore[arg-type]
    )
    return {"logged_out": True}


@router.post(
    "/customer/login",
    response_model=LoginSessionResponse,
    summary="Establish an HttpOnly customer session cookie + CSRF token",
)
def customer_login(
    payload: CustomerLoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> LoginSessionResponse:
    mode = settings.auth_mode.strip().lower()
    if payload.token and payload.token.strip():
        cleaned = payload.token.strip()
        if not _is_jwt_like(cleaned) and (mode == "oidc_jwt" or settings.is_production):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="OIDC/JWT token is required.",
            )
        principal = verify_oidc_jwt(cleaned)
        if principal.role != "customer" or not principal.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer login requires a customer identity token.",
            )
        customer_id = principal.customer_id
        subject = principal.subject
        origin_auth = principal.auth_method
        token_exp = principal.token_exp
    else:
        if mode == "oidc_jwt" or settings.is_production or settings.public_demo_mode:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="OIDC/JWT token or isolated demo session is required for customer authentication.",
            )
        cid = (payload.customer_id or "").strip()
        if not cid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="customer_id or token is required.",
            )
        cust = db.get(Customer, cid)
        if cust is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Customer '{cid}' was not found.",
            )
        customer_id = cust.id
        subject = cust.id
        origin_auth = "dev_header"
        token_exp = None

    csrf_token = resolve_csrf_token_for_login(request)
    cookie_value, exp_ts = create_session_cookie_token(
        kind="customer",
        subject=subject,
        role="customer",
        customer_id=customer_id,
        origin_auth_method=origin_auth,
        csrf_token=csrf_token,
        token_exp=token_exp,
    )
    set_session_cookies(
        response,
        cookie_name=settings.cookie_customer_name,
        session_token=cookie_value,
        csrf_token=csrf_token,
        exp_ts=exp_ts,
    )
    return LoginSessionResponse(
        authenticated=True,
        role="customer",
        customer_id=customer_id,
        auth_method="cookie_session",
        expires_at=datetime.fromtimestamp(exp_ts, tz=timezone.utc),
        csrf_token=csrf_token,
    )


@router.post(
    "/customer/logout",
    summary="Invalidate and server-side revoke the HttpOnly customer session cookie",
)
def customer_logout(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, bool]:
    raw_cookie = request.cookies.get(settings.cookie_customer_name)
    if raw_cookie:
        try:
            claims = verify_session_cookie_token(raw_cookie, expected_kind="customer")
            verify_csrf_for_cookie_request(request, claims)
            revoke_session(
                db,
                sid=str(claims.get("sid") or ""),
                kind="customer",
                expires_at=int(claims["exp"]),
            )
        except HTTPException as exc:
            if exc.status_code == 403:
                raise
    response.delete_cookie(
        key=settings.cookie_customer_name,
        path="/",
        secure=settings.effective_cookie_secure,
        samesite=settings.cookie_samesite.strip().lower(),  # type: ignore[arg-type]
    )
    return {"logged_out": True}


@router.post(
    "/demo/session",
    response_model=LoginSessionResponse,
    summary="Create an isolated sandbox customer with sample demo data and an HttpOnly cookie",
)
def start_public_demo_session(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[AgentOrchestrationService, Depends(get_agent_service)],
    payload: Annotated[DemoSessionRequest | None, Body()] = None,
) -> LoginSessionResponse:
    if not settings.public_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Isolated demo sandbox sessions are only available when PUBLIC_DEMO_MODE=true.",
        )

    persona = payload.persona if payload is not None else "ananya"
    demo_customer = create_isolated_demo_customer_bundle(
        db, persona=persona, agent_service=service
    )
    csrf_token = resolve_csrf_token_for_login(request)
    cookie_value, exp_ts = create_session_cookie_token(
        kind="customer",
        subject=demo_customer.id,
        role="customer",
        customer_id=demo_customer.id,
        origin_auth_method="dev_header",
        csrf_token=csrf_token,
    )
    set_session_cookies(
        response,
        cookie_name=settings.cookie_customer_name,
        session_token=cookie_value,
        csrf_token=csrf_token,
        exp_ts=exp_ts,
    )
    return LoginSessionResponse(
        authenticated=True,
        role="customer",
        customer_id=demo_customer.id,
        auth_method="cookie_session",
        expires_at=datetime.fromtimestamp(exp_ts, tz=timezone.utc),
        csrf_token=csrf_token,
    )


@router.post(
    "/demo/reset",
    response_model=LoginSessionResponse,
    summary="Safely restore the caller's isolated demo sandbox to original sample records",
)
def reset_public_demo_session(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[AgentOrchestrationService, Depends(get_agent_service)],
    principal: Annotated[AuthPrincipal, Depends(require_caller_principal)],
    payload: Annotated[DemoSessionRequest | None, Body()] = None,
) -> LoginSessionResponse:
    if not settings.public_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Isolated demo sandbox reset is only available when PUBLIC_DEMO_MODE=true.",
        )
    if principal.role != "customer" or not principal.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An active customer demo session is required to restore sandbox records.",
        )

    raw_cookie = request.cookies.get(settings.cookie_customer_name)
    if raw_cookie:
        try:
            old_claims = verify_session_cookie_token(raw_cookie, expected_kind="customer")
            revoke_session(
                db,
                sid=str(old_claims.get("sid") or ""),
                kind="customer",
                expires_at=int(old_claims["exp"]),
            )
        except HTTPException:
            pass

    persona = payload.persona if payload is not None else "ananya"
    demo_customer = reset_visitor_demo_sandbox(
        db,
        principal.customer_id,
        persona=persona,
        agent_service=service,
    )
    csrf_token = resolve_csrf_token_for_login(request)
    cookie_value, exp_ts = create_session_cookie_token(
        kind="customer",
        subject=demo_customer.id,
        role="customer",
        customer_id=demo_customer.id,
        origin_auth_method="dev_header",
        csrf_token=csrf_token,
    )
    set_session_cookies(
        response,
        cookie_name=settings.cookie_customer_name,
        session_token=cookie_value,
        csrf_token=csrf_token,
        exp_ts=exp_ts,
    )
    return LoginSessionResponse(
        authenticated=True,
        role="customer",
        customer_id=demo_customer.id,
        auth_method="cookie_session",
        expires_at=datetime.fromtimestamp(exp_ts, tz=timezone.utc),
        csrf_token=csrf_token,
    )


@router.get(
    "/session",
    response_model=SessionStatusResponse,
    summary="Inspect non-secret HttpOnly browser session state without exposing access tokens",
)
def get_session_status(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> SessionStatusResponse:
    customer_info: CustomerSessionInfo | None = None
    reviewer_info: ReviewerSessionInfo | None = None

    raw_cust = request.cookies.get(settings.cookie_customer_name)
    if raw_cust:
        try:
            c_claims = verify_session_cookie_token(raw_cust, expected_kind="customer")
            if is_session_revoked(db, str(c_claims.get("sid") or "")):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Customer session has been revoked.",
                )
            customer_info = CustomerSessionInfo(
                authenticated=True,
                customer_id=str(c_claims.get("customer_id") or ""),
                role="customer",
                auth_method="cookie_session",
                expires_at=datetime.fromtimestamp(int(c_claims["exp"]), tz=timezone.utc),
            )
        except HTTPException:
            response.delete_cookie(key=settings.cookie_customer_name, path="/")

    raw_rev = request.cookies.get(settings.cookie_reviewer_name)
    if raw_rev:
        try:
            r_claims = verify_session_cookie_token(raw_rev, expected_kind="reviewer")
            if is_session_revoked(db, str(r_claims.get("sid") or "")):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Reviewer session has been revoked.",
                )
            role = r_claims.get("role")
            if role in ("reviewer", "admin"):
                reviewer_info = ReviewerSessionInfo(
                    authenticated=True,
                    reviewer_id=str(r_claims.get("reviewer_id") or ""),
                    role=role,
                    auth_method="cookie_session",
                    expires_at=datetime.fromtimestamp(int(r_claims["exp"]), tz=timezone.utc),
                )
        except HTTPException:
            response.delete_cookie(key=settings.cookie_reviewer_name, path="/")

    csrf_cookie = request.cookies.get(settings.cookie_csrf_name)
    return SessionStatusResponse(
        auth_mode=settings.auth_mode,
        public_demo_mode=settings.public_demo_mode,
        customer=customer_info,
        reviewer=reviewer_info,
        csrf_token=csrf_cookie if (customer_info or reviewer_info) else None,
    )
