import threading
import time
from contextlib import AsyncExitStack, asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import models  # noqa: F401 - registers ORM models with SQLAlchemy metadata
from app.api import agent, auth, customers, health, orders, policy, subscriptions
from app.core.auth import SecurityConfigurationError, validate_security_configuration
from app.core.config import settings
from app.core.logging import configure_logging, get_logger, set_correlation_id
from app.core.rate_limit import SlidingWindowRateLimiter, resolve_client_ip
from app.db.checkpointer import CheckpointerConnectionError
from app.db.migrations import upgrade_database_safely
from app.db.seed_demo import ensure_demo_baseline_seeded
from app.db.session import SessionLocal, engine
from app.services.agent_service import AgentOrchestrationService

configure_logging()
_http_logger = get_logger("agentcore.http")
_runtime_init_lock = threading.Lock()


def _mount_mcp_app(fastapi_app: FastAPI, mcp_http_app) -> None:
    fastapi_app.router.routes[:] = [
        route
        for route in fastapi_app.router.routes
        if getattr(route, "path", None) != "/mcp"
    ]
    fastapi_app.mount("/mcp", mcp_http_app)


def _validate_security_state(fastapi_app: FastAPI) -> bool:
    try:
        validate_security_configuration(settings)
        fastapi_app.state.security_config_error = None
        return True
    except SecurityConfigurationError as exc:
        _http_logger.critical(
            "security_configuration_invalid",
            extra={"error_type": type(exc).__name__, "detail": str(exc)},
        )
        if not settings.is_serverless:
            raise
        fastapi_app.state.security_config_error = str(exc)
        fastapi_app.state.runtime_initialized = True
        return False


def ensure_runtime_initialized(
    fastapi_app: FastAPI, *, include_agent: bool = True
) -> None:
    """Idempotently validate security, apply migrations, and optionally initialize agent runtime."""
    with _runtime_init_lock:
        if agent.get_agent_service in fastapi_app.dependency_overrides:
            if getattr(fastapi_app.state, "agent_service", None) is None:
                override_service = fastapi_app.dependency_overrides[agent.get_agent_service]()
                mcp_http_app = override_service.mcp_server.http_app(
                    path="/",
                    transport="streamable-http",
                    stateless_http=settings.is_serverless,
                )
                fastapi_app.state.agent_service = override_service
                fastapi_app.state.mcp_server = override_service.mcp_server
                fastapi_app.state.mcp_http_app = mcp_http_app
                _mount_mcp_app(fastapi_app, mcp_http_app)
            fastapi_app.state.schema_initialized = True
            fastapi_app.state.runtime_initialized = True
            return

        if not _validate_security_state(fastapi_app):
            return

        try:
            if settings.auto_run_migrations and not getattr(
                fastapi_app.state, "schema_initialized", False
            ):
                upgrade_database_safely(settings.database_url, target_engine=engine)
                fastapi_app.state.schema_initialized = True

            if include_agent and getattr(fastapi_app.state, "agent_service", None) is None:
                agent_service = AgentOrchestrationService(
                    session_factory=SessionLocal,
                )
                mcp_http_app = agent_service.mcp_server.http_app(
                    path="/",
                    transport="streamable-http",
                    stateless_http=settings.is_serverless,
                )
                fastapi_app.state.agent_service = agent_service
                fastapi_app.state.mcp_server = agent_service.mcp_server
                fastapi_app.state.mcp_http_app = mcp_http_app
                _mount_mcp_app(fastapi_app, mcp_http_app)

            if (
                include_agent
                and settings.public_demo_mode
                and not getattr(fastapi_app.state, "demo_baseline_seeded", False)
            ):
                ensure_demo_baseline_seeded(
                    agent_service=getattr(fastapi_app.state, "agent_service", None)
                )
                fastapi_app.state.demo_baseline_seeded = True

            fastapi_app.state.startup_error = None
            fastapi_app.state.runtime_initialized = True
        except (
            SQLAlchemyError,
            CheckpointerConnectionError,
            OSError,
            TimeoutError,
            RuntimeError,
        ) as exc:
            _http_logger.error(
                "runtime_initialization_failed",
                extra={"error_type": type(exc).__name__},
            )
            if include_agent:
                fastapi_app.state.agent_service = None
            fastapi_app.state.startup_error = type(exc).__name__


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI):
    # In serverless environments (e.g. Vercel), keep cold-start lifespan lightweight
    # so /health responds rapidly without timing out on migrations/checkpointer setup.
    if settings.is_serverless:
        _validate_security_state(fastapi_app)
        if agent.get_agent_service in fastapi_app.dependency_overrides:
            ensure_runtime_initialized(fastapi_app, include_agent=True)
    else:
        ensure_runtime_initialized(fastapi_app, include_agent=True)

    mcp_http_app = getattr(fastapi_app.state, "mcp_http_app", None)
    agent_service = getattr(fastapi_app.state, "agent_service", None)
    owns_agent_service = (
        agent_service is not None
        and agent.get_agent_service not in fastapi_app.dependency_overrides
    )

    def _reset_state() -> None:
        svc = getattr(fastapi_app.state, "agent_service", None)
        if svc is not None and agent.get_agent_service not in fastapi_app.dependency_overrides:
            svc.close()
        fastapi_app.state.agent_service = None
        fastapi_app.state.mcp_server = None
        fastapi_app.state.mcp_http_app = None
        fastapi_app.state.schema_initialized = False
        fastapi_app.state.runtime_initialized = False
        fastapi_app.state.demo_baseline_seeded = False
        fastapi_app.state.startup_error = None
        fastapi_app.state.security_config_error = None

    if mcp_http_app is None:
        try:
            yield
        finally:
            _reset_state()
        return

    async with AsyncExitStack() as stack:
        try:
            await stack.enter_async_context(mcp_http_app.lifespan(fastapi_app))
        except RuntimeError as exc:
            _http_logger.error(
                "mcp_lifespan_failed",
                extra={"error_type": type(exc).__name__},
            )
            if not settings.is_serverless:
                raise
        try:
            yield
        finally:
            if owns_agent_service:
                agent_service.close()
            _reset_state()


app = FastAPI(
    title=settings.app_name,
    description="A policy-enforced customer operations platform.",
    version="0.1.0",
    lifespan=lifespan,
)
app.state.rate_limiter = SlidingWindowRateLimiter(
    window_seconds=settings.rate_limit_window_seconds
)


@app.get("/", tags=["health"], summary="Service status overview")
def root_status() -> dict[str, str]:
    return {
        "service": settings.app_name,
        "status": "ok",
        "health": "/health",
        "docs": "/docs",
    }


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    _http_logger.error(
        "unhandled_server_error",
        extra={
            "method": request.method,
            "path": request.url.path,
            "error_type": type(exc).__name__,
        },
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.middleware("http")
async def runtime_readiness_middleware(request: Request, call_next):
    path = request.url.path
    if (
        path not in ("/", "/health", "/docs", "/redoc", "/openapi.json")
        and not getattr(request.app.state, "runtime_initialized", False)
        and agent.get_agent_service not in request.app.dependency_overrides
    ):
        ensure_runtime_initialized(request.app, include_agent=False)

    security_error = getattr(request.app.state, "security_config_error", None)
    if security_error and path not in ("/", "/health"):
        return JSONResponse(
            status_code=503,
            content={"detail": f"Server security configuration incomplete: {security_error}"},
        )
    return await call_next(request)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    path = request.url.path
    if (
        not settings.rate_limit_enabled
        or request.method.upper() == "OPTIONS"
        or path in ("/", "/health", "/docs", "/redoc", "/openapi.json")
    ):
        return await call_next(request)

    limiter: SlidingWindowRateLimiter | None = getattr(
        request.app.state, "rate_limiter", None
    )
    if limiter is None:
        return await call_next(request)

    auth_prefix = f"{settings.api_v1_prefix}/auth"
    if path.startswith(auth_prefix):
        bucket = "auth"
        limit = settings.rate_limit_auth_max_requests
    elif request.method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
        bucket = "write"
        limit = settings.rate_limit_write_max_requests
    else:
        bucket = "read"
        limit = settings.rate_limit_read_max_requests

    trusted = {h.strip() for h in settings.trusted_proxy_hosts.split(",") if h.strip()}
    client_ip = resolve_client_ip(request, trusted)
    res = limiter.check(client_key=client_ip, bucket=bucket, limit=limit)
    if not res.allowed:
        return JSONResponse(
            status_code=429,
            content={"detail": "Rate limit exceeded. Please wait before retrying."},
            headers={
                "Retry-After": str(res.retry_after_seconds),
                "X-RateLimit-Limit": str(res.limit),
                "X-RateLimit-Remaining": "0",
            },
        )

    response = await call_next(request)
    response.headers.setdefault("X-RateLimit-Limit", str(res.limit))
    response.headers.setdefault("X-RateLimit-Remaining", str(res.remaining))
    return response


@app.middleware("http")
async def correlation_id_middleware(request: Request, call_next):
    raw_cid = request.headers.get("X-Correlation-ID", "").strip()
    correlation_id = raw_cid[:64] if raw_cid else f"req-{uuid4()}"
    set_correlation_id(correlation_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    finally:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        set_correlation_id(None)
    response.headers["X-Correlation-ID"] = correlation_id
    _http_logger.info(
        "http_request_completed",
        extra={
            "correlation_id": correlation_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": elapsed_ms,
        },
    )
    return response


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    if request.url.path in ("/docs", "/docs/oauth2-redirect", "/redoc"):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "img-src 'self' data: https://fastapi.tiangolo.com; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "frame-ancestors 'none'; base-uri 'self'",
        )
    else:
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
    if settings.is_production:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


cors_origins = [
    origin.strip().rstrip("/")
    for origin in settings.cors_origins.split(",")
    if origin.strip() and origin.strip() != "*"
]
if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Customer-Id",
            "X-Reviewer-Token",
            "X-CSRF-Token",
            "X-Correlation-Id",
        ],
        expose_headers=["X-Correlation-Id"],
    )

trusted_proxy_hosts = [
    h.strip() for h in settings.trusted_proxy_hosts.split(",") if h.strip()
]
if trusted_proxy_hosts:
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=trusted_proxy_hosts)
app.include_router(health.router)
app.include_router(auth.router, prefix=settings.api_v1_prefix)
app.include_router(customers.router, prefix=settings.api_v1_prefix)
app.include_router(orders.router, prefix=settings.api_v1_prefix)
app.include_router(subscriptions.router, prefix=settings.api_v1_prefix)
app.include_router(policy.router, prefix=settings.api_v1_prefix)
app.include_router(agent.router, prefix=settings.api_v1_prefix)
