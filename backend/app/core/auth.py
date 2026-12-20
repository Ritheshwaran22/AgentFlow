import base64
import hashlib
import hmac
import json
import secrets
import ssl
import time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlparse
from uuid import uuid4

import httpx
import jwt
from fastapi import Depends, Header, HTTPException, Request, Response, status
from jwt import InvalidTokenError, PyJWKClient, PyJWKClientError
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.db.session import get_db
from app.models.revoked_session import RevokedSession

_ASYMMETRIC_ALGORITHMS = {
    "RS256",
    "RS384",
    "RS512",
    "ES256",
    "ES384",
    "ES512",
    "PS256",
    "PS384",
    "PS512",
}
_SYMMETRIC_ALGORITHMS = {"HS256", "HS384", "HS512"}


class SecurityConfigurationError(RuntimeError):
    """Raised on startup when production security requirements are not met."""


class AuthPrincipal(BaseModel):
    """Server-verified caller identity across OIDC/JWT, cookie, and development auth modes."""

    subject: str
    role: Literal["customer", "reviewer", "admin"]
    customer_id: str | None = None
    reviewer_id: str | None = None
    auth_method: Literal["oidc_jwt", "dev_token", "dev_header", "dev_anonymous", "cookie_session"]
    token_exp: int | None = None


class ReviewerPrincipal(BaseModel):
    """Server-verified reviewer identity."""

    reviewer_id: str
    role: Literal["reviewer", "admin"]
    subject: str | None = None
    auth_method: Literal["oidc_jwt", "dev_token", "cookie_session"] = "dev_token"
    token_exp: int | None = None


class MCPPrincipal(BaseModel):
    """Server-verified MCP caller identity."""

    caller_id: str
    role: Literal["agent_workflow", "operator"]


class UnauthorizedMCPError(PermissionError):
    """Raised when an MCP tool or server request lacks valid authorization."""


def _validate_non_default_secrets(app_settings: Settings, *, label: str) -> None:
    if (
        not app_settings.approval_signing_secret
        or app_settings.approval_signing_secret == app_settings.dev_approval_signing_secret
    ):
        raise SecurityConfigurationError(
            f"{label} requires a non-default APPROVAL_SIGNING_SECRET."
        )
    if (
        not app_settings.mcp_auth_token
        or app_settings.mcp_auth_token == app_settings.dev_mcp_token
    ):
        raise SecurityConfigurationError(
            f"{label} requires a non-default MCP_AUTH_TOKEN."
        )
    if (
        not app_settings.session_signing_secret
        or app_settings.session_signing_secret == app_settings.dev_session_signing_secret
    ):
        raise SecurityConfigurationError(
            f"{label} requires a non-default SESSION_SIGNING_SECRET."
        )


def validate_security_configuration(app_settings: Settings) -> None:
    """Fail closed at startup if production or public demo security requirements are not met."""
    mode = app_settings.auth_mode.strip().lower()
    if mode not in ("development", "oidc_jwt"):
        raise SecurityConfigurationError(
            f"Unsupported AUTH_MODE '{app_settings.auth_mode}'. Must be 'development' or 'oidc_jwt'."
        )

    configured_algs = [
        alg.strip().lower()
        for alg in app_settings.oidc_algorithms.split(",")
        if alg.strip()
    ]
    if "none" in configured_algs:
        raise SecurityConfigurationError(
            "OIDC_ALGORITHMS must not include the insecure 'none' algorithm."
        )

    samesite = app_settings.cookie_samesite.strip().lower()
    if samesite not in ("lax", "strict", "none"):
        raise SecurityConfigurationError(
            f"Unsupported COOKIE_SAMESITE '{app_settings.cookie_samesite}'. Must be lax, strict, or none."
        )
    if samesite == "none" and not app_settings.effective_cookie_secure:
        raise SecurityConfigurationError(
            "COOKIE_SAMESITE=none requires COOKIE_SECURE=true."
        )

    cors_entries = [
        origin.strip() for origin in app_settings.cors_origins.split(",") if origin.strip()
    ]

    if app_settings.is_production:
        if mode != "oidc_jwt":
            raise SecurityConfigurationError(
                "Production mode requires AUTH_MODE=oidc_jwt; development auth is forbidden."
            )
        if not app_settings.oidc_issuer or not app_settings.oidc_audience:
            raise SecurityConfigurationError(
                "Production mode requires OIDC_ISSUER and OIDC_AUDIENCE."
            )
        if not (
            app_settings.oidc_jwks_url
            or app_settings.oidc_discovery_url
            or app_settings.oidc_public_key_pem
            or app_settings.oidc_jwt_secret
        ):
            raise SecurityConfigurationError(
                "Production mode requires OIDC_JWKS_URL, OIDC_DISCOVERY_URL, "
                "OIDC_PUBLIC_KEY_PEM, or OIDC_JWT_SECRET."
            )
        for endpoint_name, endpoint_url in (
            ("OIDC_JWKS_URL", app_settings.oidc_jwks_url),
            ("OIDC_DISCOVERY_URL", app_settings.oidc_discovery_url),
        ):
            if endpoint_url:
                parsed_url = urlparse(endpoint_url.strip())
                is_local = parsed_url.hostname in ("127.0.0.1", "localhost", "::1")
                if parsed_url.scheme != "https" and not is_local:
                    raise SecurityConfigurationError(
                        f"Production mode requires {endpoint_name} to use HTTPS."
                    )
        if app_settings.oidc_ca_bundle and not Path(app_settings.oidc_ca_bundle).is_file():
            raise SecurityConfigurationError(
                "Configured OIDC_CA_BUNDLE file does not exist."
            )
        if "*" in cors_entries:
            raise SecurityConfigurationError(
                "Production mode forbids wildcard '*' in CORS_ORIGINS when credentials are enabled."
            )
        _validate_non_default_secrets(app_settings, label="Production mode")
    elif app_settings.public_demo_mode:
        if "*" in cors_entries or not cors_entries:
            raise SecurityConfigurationError(
                "Public demo mode requires explicit non-wildcard CORS_ORIGINS."
            )
        _validate_non_default_secrets(app_settings, label="Public demo mode")
        if mode == "development":
            raw_tokens = app_settings.dev_reviewer_tokens or ""
            for forbidden in ("dev-reviewer-token", "dev-admin-token"):
                if forbidden in raw_tokens:
                    raise SecurityConfigurationError(
                        "Public demo mode forbids default development reviewer tokens."
                    )


def _build_ssl_context(ca_bundle: str | None) -> ssl.SSLContext | None:
    if not ca_bundle:
        return None
    return ssl.create_default_context(cafile=ca_bundle)


@lru_cache(maxsize=8)
def _get_jwk_client(jwks_url: str, ca_bundle: str | None = None) -> PyJWKClient:
    ssl_context = _build_ssl_context(ca_bundle)
    if ssl_context is not None:
        return PyJWKClient(
            jwks_url,
            cache_keys=True,
            lifespan=300,
            timeout=5,
            ssl_context=ssl_context,
        )
    return PyJWKClient(jwks_url, cache_keys=True, lifespan=300, timeout=5)


@lru_cache(maxsize=8)
def _discover_oidc_jwks_uri(
    discovery_url: str, expected_issuer: str, ca_bundle: str | None = None
) -> str:
    ssl_ctx = _build_ssl_context(ca_bundle)
    resp = httpx.get(
        discovery_url,
        timeout=5.0,
        verify=ssl_ctx if ssl_ctx is not None else True,
    )
    resp.raise_for_status()
    doc = resp.json()
    if not isinstance(doc, dict):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OIDC discovery document must be a JSON object.",
        )
    doc_issuer = str(doc.get("issuer") or "").rstrip("/")
    if doc_issuer != expected_issuer.rstrip("/"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OIDC discovery issuer mismatch.",
        )
    jwks_uri = str(doc.get("jwks_uri") or "").strip()
    if not jwks_uri:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OIDC discovery document missing jwks_uri.",
        )
    return jwks_uri


def _resolve_allowed_algorithms(cfg: Settings, *, asymmetric_only: bool) -> list[str]:
    parsed = [
        alg.strip().upper()
        for alg in cfg.oidc_algorithms.split(",")
        if alg.strip() and alg.strip().lower() != "none"
    ]
    pool = _ASYMMETRIC_ALGORITHMS if asymmetric_only else (_ASYMMETRIC_ALGORITHMS | _SYMMETRIC_ALGORITHMS)
    allowed = [alg for alg in parsed if alg in pool]
    if not allowed and asymmetric_only:
        allowed = ["RS256", "ES256"]
    return allowed


def _extract_roles(claims: dict[str, Any], roles_claim: str) -> set[str]:
    raw_roles = claims.get(roles_claim)
    if raw_roles is None:
        raw_roles = claims.get("role") or claims.get("scope")

    if isinstance(raw_roles, str):
        return {part.strip().lower() for part in raw_roles.replace(",", " ").split() if part.strip()}
    if isinstance(raw_roles, list | tuple | set):
        return {str(item).strip().lower() for item in raw_roles if str(item).strip()}
    return set()


def verify_oidc_jwt(token: str, *, app_settings: Settings | None = None) -> AuthPrincipal:
    """Verify an OIDC/JWT Bearer token using JWKS, PEM public key, or configured secret."""
    cfg = app_settings or settings

    if not cfg.oidc_issuer or not cfg.oidc_audience:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OIDC/JWT authentication is not configured on the server.",
        )

    asymmetric_mode = bool(
        cfg.oidc_jwks_url or cfg.oidc_discovery_url or cfg.oidc_public_key_pem
    )
    algorithms = _resolve_allowed_algorithms(cfg, asymmetric_only=asymmetric_mode)
    if not algorithms:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No allowed JWT signature algorithms configured.",
        )

    decode_options = {
        "require": ["exp", "iss", "aud", "sub"],
        "verify_signature": True,
        "verify_exp": True,
        "verify_nbf": True,
        "verify_iss": True,
        "verify_aud": True,
    }

    try:
        header = jwt.get_unverified_header(token)
        token_alg = str(header.get("alg", "")).strip().upper()
        if token_alg == "NONE" or token_alg not in algorithms:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="JWT algorithm is not permitted.",
            )

        if cfg.oidc_jwks_url or cfg.oidc_discovery_url:
            jwks_url = cfg.oidc_jwks_url or _discover_oidc_jwks_uri(
                str(cfg.oidc_discovery_url),
                cfg.oidc_issuer,
                cfg.oidc_ca_bundle,
            )
            jwk_client = _get_jwk_client(jwks_url, cfg.oidc_ca_bundle)
            try:
                signing_key = jwk_client.get_signing_key_from_jwt(token).key
                claims: dict[str, Any] = jwt.decode(
                    token,
                    key=signing_key,
                    algorithms=algorithms,
                    audience=cfg.oidc_audience,
                    issuer=cfg.oidc_issuer,
                    options=decode_options,
                    leeway=0,
                )
            except (PyJWKClientError, InvalidTokenError):
                # Refresh discovery & JWKS once on key rotation / unknown kid cache miss
                _discover_oidc_jwks_uri.cache_clear()
                _get_jwk_client.cache_clear()
                refreshed_url = cfg.oidc_jwks_url or _discover_oidc_jwks_uri(
                    str(cfg.oidc_discovery_url),
                    cfg.oidc_issuer,
                    cfg.oidc_ca_bundle,
                )
                refreshed_client = _get_jwk_client(refreshed_url, cfg.oidc_ca_bundle)
                signing_key = refreshed_client.get_signing_key_from_jwt(token).key
                claims = jwt.decode(
                    token,
                    key=signing_key,
                    algorithms=algorithms,
                    audience=cfg.oidc_audience,
                    issuer=cfg.oidc_issuer,
                    options=decode_options,
                    leeway=0,
                )
        elif cfg.oidc_public_key_pem:
            claims = jwt.decode(
                token,
                key=cfg.oidc_public_key_pem,
                algorithms=algorithms,
                audience=cfg.oidc_audience,
                issuer=cfg.oidc_issuer,
                options=decode_options,
                leeway=0,
            )
        elif cfg.oidc_jwt_secret:
            claims = jwt.decode(
                token,
                key=cfg.oidc_jwt_secret,
                algorithms=algorithms,
                audience=cfg.oidc_audience,
                issuer=cfg.oidc_issuer,
                options=decode_options,
                leeway=0,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="No JWT verification key configured.",
            )
    except HTTPException:
        raise
    except (InvalidTokenError, Exception) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired authentication token: {type(exc).__name__}.",
        ) from exc

    subject = str(claims.get("sub", "")).strip()
    if not subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is missing subject claim.",
        )

    roles = _extract_roles(claims, cfg.oidc_roles_claim)
    raw_exp = claims.get("exp")
    token_exp = int(raw_exp) if isinstance(raw_exp, int | float) else None
    if "admin" in roles:
        return AuthPrincipal(
            subject=subject,
            role="admin",
            reviewer_id=subject,
            auth_method="oidc_jwt",
            token_exp=token_exp,
        )
    if "reviewer" in roles:
        return AuthPrincipal(
            subject=subject,
            role="reviewer",
            reviewer_id=subject,
            auth_method="oidc_jwt",
            token_exp=token_exp,
        )

    customer_id = str(claims.get(cfg.oidc_customer_id_claim) or subject).strip()
    return AuthPrincipal(
        subject=subject,
        role="customer",
        customer_id=customer_id,
        auth_method="oidc_jwt",
        token_exp=token_exp,
    )


def _parse_reviewer_tokens(app_settings: Settings) -> dict[str, ReviewerPrincipal]:
    if (
        app_settings.is_production
        or app_settings.auth_mode.strip().lower() != "development"
    ):
        return {}

    registry: dict[str, ReviewerPrincipal] = {}
    for entry in app_settings.dev_reviewer_tokens.split(","):
        cleaned = entry.strip()
        if not cleaned or "=" not in cleaned:
            continue
        token, identity = cleaned.split("=", 1)
        token = token.strip()
        if ":" in identity:
            reviewer_id, role = identity.split(":", 1)
        else:
            reviewer_id, role = identity, "reviewer"
        role_clean = role.strip().lower()
        if token and reviewer_id.strip() and role_clean in ("reviewer", "admin"):
            registry[token] = ReviewerPrincipal(
                reviewer_id=reviewer_id.strip(),
                role=role_clean,  # type: ignore[arg-type]
                subject=reviewer_id.strip(),
                auth_method="dev_token",
            )
    return registry


def _extract_bearer_token(authorization: str | None) -> str | None:
    if authorization and authorization.strip():
        parts = authorization.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    return None


def _extract_token(authorization: str | None, header_token: str | None) -> str | None:
    if header_token and header_token.strip():
        return header_token.strip()
    return _extract_bearer_token(authorization)


def _is_jwt_like(token: str) -> bool:
    return token.count(".") == 2


def authenticate_reviewer_token(
    token: str | None, *, app_settings: Settings | None = None
) -> ReviewerPrincipal:
    """Verify reviewer identity using OIDC JWT (production/configured) or dev tokens."""
    cleaned_token = (token or "").strip()
    if not cleaned_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing reviewer authentication credentials.",
        )

    cfg = app_settings or settings
    mode = cfg.auth_mode.strip().lower()

    if mode == "oidc_jwt" or cfg.is_production or _is_jwt_like(cleaned_token):
        principal = verify_oidc_jwt(cleaned_token, app_settings=cfg)
        if principal.role not in ("reviewer", "admin") or not principal.reviewer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Caller does not hold reviewer or admin permissions.",
            )
        return ReviewerPrincipal(
            reviewer_id=principal.reviewer_id,
            role=principal.role,
            subject=principal.subject,
            auth_method="oidc_jwt",
            token_exp=principal.token_exp,
        )

    registry = _parse_reviewer_tokens(cfg)
    for expected_token, principal in registry.items():
        if hmac.compare_digest(cleaned_token, expected_token):
            return principal

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Caller is not an authorized reviewer.",
    )


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(f"{encoded}{padding}".encode("ascii"))


def _hash_csrf(csrf_token: str) -> str:
    return hashlib.sha256(csrf_token.encode("utf-8")).hexdigest()


def create_session_cookie_token(
    *,
    kind: Literal["customer", "reviewer"],
    subject: str,
    role: str,
    customer_id: str | None = None,
    reviewer_id: str | None = None,
    origin_auth_method: str,
    csrf_token: str,
    token_exp: int | None = None,
    app_settings: Settings | None = None,
) -> tuple[str, int]:
    """Create an HMAC-SHA256 signed session payload for HttpOnly browser cookies."""
    cfg = app_settings or settings
    secret = cfg.effective_session_signing_secret
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session signing secret is not configured.",
        )

    now_ts = int(time.time())
    default_exp = now_ts + max(60, cfg.session_ttl_seconds)
    exp_ts = min(default_exp, int(token_exp)) if token_exp is not None else default_exp
    payload = {
        "sid": str(uuid4()),
        "kind": kind,
        "sub": subject,
        "role": role,
        "customer_id": customer_id,
        "reviewer_id": reviewer_id,
        "origin_auth": origin_auth_method,
        "csrf_hash": _hash_csrf(csrf_token),
        "iat": now_ts,
        "exp": exp_ts,
    }
    encoded = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()
    )
    return f"{encoded}.{sig}", exp_ts


def verify_session_cookie_token(
    raw_cookie: str | None,
    *,
    expected_kind: Literal["customer", "reviewer"] | None = None,
    app_settings: Settings | None = None,
) -> dict[str, Any]:
    """Verify signed HttpOnly session cookie integrity, expiration, and kind."""
    if not raw_cookie or "." not in raw_cookie:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session cookie missing or malformed.",
        )
    cfg = app_settings or settings
    secret = cfg.effective_session_signing_secret
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session verification key is not configured.",
        )

    try:
        encoded, provided_sig = raw_cookie.strip().split(".", 1)
        expected_sig = _b64url_encode(
            hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(provided_sig, expected_sig):
            raise ValueError("Invalid session cookie signature.")
        claims = json.loads(_b64url_decode(encoded).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session cookie.",
        ) from exc

    now_ts = int(time.time())
    if int(claims.get("exp", 0)) <= now_ts:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired. Please sign in again.",
        )
    if expected_kind and claims.get("kind") != expected_kind:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Session role does not match target workspace.",
        )
    return claims


def verify_csrf_for_cookie_request(
    request: Request,
    session_claims: dict[str, Any],
    *,
    app_settings: Settings | None = None,
) -> None:
    """Enforce Origin + bound X-CSRF-Token double-submit checks for cookie-authenticated mutations."""
    if request.method.upper() in ("GET", "HEAD", "OPTIONS"):
        return

    cfg = app_settings or settings
    origin = request.headers.get("origin")
    if origin:
        allowed_origins = {
            o.strip().rstrip("/").lower()
            for o in cfg.cors_origins.split(",")
            if o.strip()
        }
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        scheme = request.url.scheme
        if cfg.is_serverless:
            fwd_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
            if fwd_proto in ("http", "https"):
                scheme = fwd_proto
        if host:
            allowed_origins.add(f"{scheme}://{host}".lower())
        if origin.strip().rstrip("/").lower() not in allowed_origins:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin request rejected by CSRF origin policy.",
            )

    csrf_cookie = (request.cookies.get(cfg.cookie_csrf_name) or "").strip()
    csrf_header = (request.headers.get("x-csrf-token") or "").strip()
    expected_hash = str(session_claims.get("csrf_hash") or "")
    if (
        not csrf_cookie
        or not csrf_header
        or not hmac.compare_digest(csrf_cookie, csrf_header)
        or not hmac.compare_digest(_hash_csrf(csrf_header), expected_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF verification failed: missing or invalid X-CSRF-Token.",
        )


def resolve_csrf_token_for_login(request: Request, app_settings: Settings | None = None) -> str:
    cfg = app_settings or settings
    existing = (request.cookies.get(cfg.cookie_csrf_name) or "").strip()
    if len(existing) >= 24:
        return existing
    return secrets.token_urlsafe(32)


def set_session_cookies(
    response: Response,
    *,
    cookie_name: str,
    session_token: str,
    csrf_token: str,
    exp_ts: int,
    app_settings: Settings | None = None,
) -> None:
    cfg = app_settings or settings
    max_age = max(1, exp_ts - int(time.time()))
    samesite_val = cfg.cookie_samesite.strip().lower()
    if samesite_val not in ("lax", "strict", "none"):
        samesite_val = "lax"
    secure_flag = cfg.effective_cookie_secure

    response.set_cookie(
        key=cookie_name,
        value=session_token,
        httponly=True,
        secure=secure_flag,
        samesite=samesite_val,  # type: ignore[arg-type]
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=cfg.cookie_csrf_name,
        value=csrf_token,
        httponly=False,
        secure=secure_flag,
        samesite=samesite_val,  # type: ignore[arg-type]
        max_age=max(max_age, cfg.session_ttl_seconds),
        path="/",
    )


def cleanup_expired_revocations(
    db: Session, *, now_utc: datetime | None = None
) -> int:
    """Remove expired session revocation records once their underlying sessions expire."""
    current = now_utc or datetime.now(timezone.utc)
    try:
        res = db.execute(
            delete(RevokedSession).where(RevokedSession.expires_at <= current)
        )
        db.commit()
        return int(res.rowcount or 0)
    except SQLAlchemyError:
        db.rollback()
        return 0


def revoke_session(
    db: Session,
    *,
    sid: str,
    kind: Literal["customer", "reviewer"],
    expires_at: int | datetime,
) -> None:
    """Persist server-side revocation for a logged-out session ID without storing raw secrets."""
    if not sid:
        return
    now_utc = datetime.now(timezone.utc)
    exp_dt = (
        expires_at
        if isinstance(expires_at, datetime)
        else datetime.fromtimestamp(int(expires_at), tz=timezone.utc)
    )
    try:
        db.execute(delete(RevokedSession).where(RevokedSession.expires_at <= now_utc))
        bind = getattr(db, "bind", None)
        if bind is None:
            get_bind = getattr(db, "get_bind", None)
            bind = get_bind() if callable(get_bind) else None
        dialect_name = bind.dialect.name if bind is not None else ""
        values = {
            "sid": sid,
            "kind": kind,
            "expires_at": exp_dt,
            "revoked_at": now_utc,
        }
        if dialect_name == "postgresql":
            db.execute(
                pg_insert(RevokedSession)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["sid"])
            )
        elif dialect_name == "sqlite":
            db.execute(
                sqlite_insert(RevokedSession)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["sid"])
            )
        else:
            if db.get(RevokedSession, sid) is None:
                db.add(RevokedSession(**values))
        db.commit()
    except IntegrityError:
        db.rollback()


def is_session_revoked(db: Session | None, sid: str | None) -> bool:
    """Return True when a session ID has been explicitly revoked server-side."""
    if db is None or not sid:
        return False
    return db.get(RevokedSession, sid) is not None


def resolve_reviewer_from_request(
    request: Request,
    authorization: str | None = None,
    x_reviewer_token: str | None = None,
    *,
    db: Session | None = None,
    app_settings: Settings | None = None,
) -> ReviewerPrincipal:
    """Authenticate reviewer from stateless headers or HttpOnly reviewer session cookie + CSRF."""
    cfg = app_settings or settings
    token = _extract_token(authorization, x_reviewer_token)
    if token:
        return authenticate_reviewer_token(token, app_settings=cfg)

    raw_cookie = request.cookies.get(cfg.cookie_reviewer_name)
    if raw_cookie:
        claims = verify_session_cookie_token(
            raw_cookie, expected_kind="reviewer", app_settings=cfg
        )
        verify_csrf_for_cookie_request(request, claims, app_settings=cfg)
        if is_session_revoked(db, str(claims.get("sid") or "")):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been revoked. Please sign in again.",
            )
        role = claims.get("role")
        reviewer_id = claims.get("reviewer_id")
        if role not in ("reviewer", "admin") or not reviewer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Reviewer session does not hold reviewer permissions.",
            )
        return ReviewerPrincipal(
            reviewer_id=str(reviewer_id),
            role=role,
            subject=str(claims.get("sub") or reviewer_id),
            auth_method="cookie_session",
            token_exp=int(claims.get("exp")) if claims.get("exp") else None,
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing reviewer authentication credentials.",
    )


def require_authorized_reviewer(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
    x_reviewer_token: Annotated[str | None, Header(alias="X-Reviewer-Token")] = None,
) -> ReviewerPrincipal:
    """FastAPI dependency enforcing server-side reviewer authorization."""
    return resolve_reviewer_from_request(
        request, authorization, x_reviewer_token, db=db
    )


def resolve_caller_principal(
    authorization: Annotated[str | None, Header()] = None,
    x_customer_id: Annotated[str | None, Header(alias="X-Customer-Id")] = None,
    *,
    app_settings: Settings | None = None,
) -> AuthPrincipal:
    """Resolve the caller principal for customer/order/subscription/agent endpoints.

    In production or AUTH_MODE=oidc_jwt, a valid OIDC/JWT Bearer token is mandatory.
    In development mode, a Bearer JWT (when provided) is strictly verified, X-Customer-Id
    scopes the session to that customer, and unauthenticated dev calls remain isolated
    to development mode only.
    """
    cfg = app_settings or settings
    mode = cfg.auth_mode.strip().lower()
    bearer = _extract_bearer_token(authorization)

    if mode == "oidc_jwt" or cfg.is_production:
        if not bearer:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication bearer token is required.",
            )
        return verify_oidc_jwt(bearer, app_settings=cfg)

    if bearer:
        if _is_jwt_like(bearer):
            return verify_oidc_jwt(bearer, app_settings=cfg)
        registry = _parse_reviewer_tokens(cfg)
        for expected_token, rev in registry.items():
            if hmac.compare_digest(bearer, expected_token):
                return AuthPrincipal(
                    subject=rev.reviewer_id,
                    role=rev.role,
                    reviewer_id=rev.reviewer_id,
                    auth_method="dev_token",
                )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer authentication token.",
        )

    if cfg.public_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated demo session or token is required.",
        )

    if x_customer_id and x_customer_id.strip():
        cid = x_customer_id.strip()
        return AuthPrincipal(
            subject=cid,
            role="customer",
            customer_id=cid,
            auth_method="dev_header",
        )

    return AuthPrincipal(
        subject="dev-anonymous",
        role="customer",
        customer_id=None,
        auth_method="dev_anonymous",
    )


def require_caller_principal(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
    x_customer_id: Annotated[str | None, Header(alias="X-Customer-Id")] = None,
) -> AuthPrincipal:
    bearer = _extract_bearer_token(authorization)
    if bearer:
        return resolve_caller_principal(authorization, x_customer_id)

    raw_cust_cookie = request.cookies.get(settings.cookie_customer_name)
    if raw_cust_cookie:
        claims = verify_session_cookie_token(
            raw_cust_cookie, expected_kind="customer", app_settings=settings
        )
        verify_csrf_for_cookie_request(request, claims, app_settings=settings)
        if is_session_revoked(db, str(claims.get("sid") or "")):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been revoked. Please sign in again.",
            )
        return AuthPrincipal(
            subject=str(claims.get("sub") or ""),
            role="customer",
            customer_id=str(claims.get("customer_id") or "") or None,
            auth_method="cookie_session",
            token_exp=int(claims.get("exp")) if claims.get("exp") else None,
        )

    raw_rev_cookie = request.cookies.get(settings.cookie_reviewer_name)
    if raw_rev_cookie:
        claims = verify_session_cookie_token(
            raw_rev_cookie, expected_kind="reviewer", app_settings=settings
        )
        verify_csrf_for_cookie_request(request, claims, app_settings=settings)
        if is_session_revoked(db, str(claims.get("sid") or "")):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been revoked. Please sign in again.",
            )
        role = claims.get("role")
        if role in ("reviewer", "admin"):
            return AuthPrincipal(
                subject=str(claims.get("sub") or ""),
                role=role,
                reviewer_id=str(claims.get("reviewer_id") or "") or None,
                auth_method="cookie_session",
                token_exp=int(claims.get("exp")) if claims.get("exp") else None,
            )

    return resolve_caller_principal(authorization, x_customer_id)


def assert_customer_access(principal: AuthPrincipal, target_customer_id: str) -> None:
    """Enforce customer ownership when caller has a bound customer identity."""
    if principal.role in ("reviewer", "admin"):
        return
    if principal.customer_id is not None and principal.customer_id != target_customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: caller cannot access another customer's records.",
        )


def verify_mcp_token(
    token: str | None, *, app_settings: Settings | None = None
) -> MCPPrincipal:
    """Validate an MCP caller token against configured MCP credentials."""
    cfg = app_settings or settings
    expected = cfg.effective_mcp_token
    if not token or not expected or not hmac.compare_digest(token.strip(), expected):
        raise UnauthorizedMCPError("Invalid or missing MCP authentication token.")

    return MCPPrincipal(caller_id="agentcore-workflow", role="agent_workflow")
