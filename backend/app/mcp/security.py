import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastmcp import Context
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_access_token
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import MCPPrincipal, UnauthorizedMCPError, verify_mcp_token
from app.core.config import Settings, settings
from app.models.approval_token import UsedApprovalToken


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(f"{encoded}{padding}".encode("ascii"))


def sign_approval_proof(
    *,
    thread_id: str,
    customer_id: str,
    reviewer_id: str,
    app_settings: Settings | None = None,
    ttl_seconds: int | None = None,
    now_utc: datetime | None = None,
) -> str:
    """Create a short-lived, single-use HMAC-SHA256 approval proof bound to thread/customer/reviewer."""
    cfg = app_settings or settings
    secret = cfg.effective_approval_signing_secret.encode()
    if not secret:
        raise ValueError("Approval signing secret is not configured.")

    ttl = ttl_seconds if ttl_seconds is not None else cfg.approval_proof_ttl_seconds
    now_ts = int((now_utc or datetime.now(timezone.utc)).timestamp())
    claims = {
        "jti": str(uuid4()),
        "thread_id": thread_id,
        "customer_id": customer_id,
        "reviewer_id": reviewer_id,
        "iat": now_ts,
        "exp": now_ts + ttl,
    }
    payload_b64 = _b64url_encode(
        json.dumps(claims, separators=(",", ":"), sort_keys=True).encode()
    )
    sig = hmac.new(secret, payload_b64.encode(), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


def decode_and_verify_approval_proof(
    proof: str | None,
    *,
    thread_id: str,
    customer_id: str,
    reviewer_id: str | None,
    app_settings: Settings | None = None,
    now_utc: datetime | None = None,
) -> dict[str, object] | None:
    """Verify HMAC signature, TTL expiry, and exact thread/customer/reviewer bindings."""
    if not proof or not reviewer_id or "." not in proof:
        return None
    cfg = app_settings or settings
    secret = cfg.effective_approval_signing_secret.encode()
    if not secret:
        return None

    payload_b64, sig = proof.rsplit(".", 1)
    expected_sig = hmac.new(secret, payload_b64.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None

    try:
        claims = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None

    if not isinstance(claims, dict):
        return None
    if (
        claims.get("thread_id") != thread_id
        or claims.get("customer_id") != customer_id
        or claims.get("reviewer_id") != reviewer_id
        or not claims.get("jti")
    ):
        return None

    exp = claims.get("exp")
    if not isinstance(exp, int):
        return None
    current_ts = int((now_utc or datetime.now(timezone.utc)).timestamp())
    if current_ts > exp:
        return None
    return claims


def verify_approval_proof(
    proof: str | None,
    *,
    thread_id: str,
    customer_id: str,
    reviewer_id: str | None,
    app_settings: Settings | None = None,
) -> bool:
    """Stateless verification helper for approval proof validity."""
    return (
        decode_and_verify_approval_proof(
            proof,
            thread_id=thread_id,
            customer_id=customer_id,
            reviewer_id=reviewer_id,
            app_settings=app_settings,
        )
        is not None
    )


def verify_and_consume_approval_proof(
    db: Session,
    proof: str | None,
    *,
    thread_id: str,
    customer_id: str,
    reviewer_id: str | None,
    app_settings: Settings | None = None,
    now_utc: datetime | None = None,
) -> tuple[bool, str | None]:
    """Verify approval proof and consume its JTI in DB to prevent approval replay."""
    current_utc = now_utc or datetime.now(timezone.utc)
    claims = decode_and_verify_approval_proof(
        proof,
        thread_id=thread_id,
        customer_id=customer_id,
        reviewer_id=reviewer_id,
        app_settings=app_settings,
        now_utc=current_utc,
    )
    if claims is None:
        return False, "Missing, expired, or invalid human reviewer approval proof."

    jti = str(claims["jti"])
    if db.get(UsedApprovalToken, jti) is not None:
        return False, "Approval proof replay detected: token has already been used."

    db.add(
        UsedApprovalToken(
            jti=jti,
            thread_id=thread_id,
            customer_id=customer_id,
            reviewer_id=str(reviewer_id),
            used_at=current_utc,
        )
    )
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return False, "Approval proof replay blocked by database constraint."
    return True, None


def authorize_mcp_tool_call(
    ctx: Context | None, *, app_settings: Settings | None = None
) -> MCPPrincipal:
    """Enforce server-side MCP caller authentication across HTTP and in-memory transports."""
    try:
        access_token = get_access_token()
    except RuntimeError:
        access_token = None

    if access_token is not None:
        return MCPPrincipal(caller_id=access_token.client_id, role="agent_workflow")

    token: str | None = None
    if ctx is not None and ctx.request_context is not None and ctx.request_context.meta is not None:
        meta_dict = dict(ctx.request_context.meta)
        raw_token = meta_dict.get("mcp_token")
        if isinstance(raw_token, str):
            token = raw_token

    try:
        return verify_mcp_token(token, app_settings=app_settings)
    except UnauthorizedMCPError as exc:
        raise ToolError(str(exc)) from exc


def approval_proof_expiry_iso(ttl_seconds: int = 300) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat()
