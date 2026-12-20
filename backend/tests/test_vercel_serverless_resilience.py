from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import BACKEND_DIR, Settings
from app.db.session import normalize_libpq_database_url, normalize_sqlalchemy_database_url
from app.main import app


def test_serverless_redirects_default_sqlite_paths_to_writable_temp(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    serverless_cfg = Settings(_env_file=None)
    tmp_dir = Path(tempfile.gettempdir())

    assert serverless_cfg.is_serverless is True
    assert serverless_cfg.database_url == f"sqlite:///{(tmp_dir / 'agentcore.db').as_posix()}"
    assert Path(serverless_cfg.checkpoint_db_path).parent != BACKEND_DIR
    assert Path(serverless_cfg.checkpoint_db_path).parent == tmp_dir


def test_serverless_preserves_explicit_postgres_url(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    pg_url = "postgres://user:pass@db.example.com:5432/agentcore?sslmode=require"
    cfg = Settings(_env_file=None, database_url=f'"{pg_url}"')

    assert cfg.database_url == pg_url
    assert normalize_sqlalchemy_database_url(cfg.database_url).startswith(
        "postgresql+psycopg://"
    )
    assert normalize_libpq_database_url(cfg.database_url).startswith("postgresql://")


def test_serverless_degraded_health_and_fail_closed_when_security_invalid(monkeypatch):
    from app.main import settings as app_settings

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(app_settings, "environment", "production")
    monkeypatch.setattr(app_settings, "auth_mode", "development")

    with TestClient(app) as client:
        health_res = client.get("/health")
        assert health_res.status_code == 503
        body = health_res.json()
        assert body["status"] == "degraded"
        assert "AUTH_MODE=oidc_jwt" in body["detail"]

        # Fail closed on protected endpoints when security config is invalid
        cust_res = client.get("/api/v1/customers")
        assert cust_res.status_code == 503


def test_serverless_degraded_health_on_db_startup_failure(monkeypatch):
    from app.main import settings as app_settings

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(app_settings, "environment", "development")
    monkeypatch.setattr(app_settings, "auth_mode", "development")

    def _boom(*_args, **_kwargs):
        raise TimeoutError("simulated cold-start DB timeout")

    monkeypatch.setattr("app.main.upgrade_database_safely", _boom)
    monkeypatch.setattr(
        "app.api.health.check_database_connectivity",
        lambda: (False, "Database connectivity check failed (OperationalError)."),
    )

    with TestClient(app) as client:
        res = client.get("/health")
        assert res.status_code == 503
        assert res.json()["status"] == "degraded"
        # Protected API route catches DB failure and surfaces degraded state cleanly
        client.get("/api/v1/auth/session")
        assert getattr(app.state, "startup_error", None) == "TimeoutError"
        res_after = client.get("/health")
        assert res_after.status_code == 503
        assert res_after.json()["status"] == "degraded"
        root = client.get("/")
        assert root.status_code == 200
        assert root.json()["status"] == "ok"


def test_asgi_request_without_lifespan_initializes_lazily(client: TestClient):
    # Reset app state cleanly to verify ASGI paths work even without lifespan startup
    app.state.agent_service = None
    app.state.runtime_initialized = False

    async def _call_root():
        sent = []
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "https",
            "path": "/health",
            "raw_path": b"/health",
            "query_string": b"",
            "headers": [(b"host", b"backend-m3ee.vercel.app")],
        }

        async def _recv():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def _send(msg):
            sent.append(msg)

        await app(scope, _recv, _send)
        return sent

    events = asyncio.run(_call_root())
    assert events[0]["status"] == 200
