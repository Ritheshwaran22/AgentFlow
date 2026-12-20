from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.auth import SecurityConfigurationError, validate_security_configuration
from app.core.config import Settings, settings
from app.main import app


def test_public_demo_mode_rejects_default_secrets_and_default_tokens():
    with pytest.raises(SecurityConfigurationError):
        validate_security_configuration(
            Settings(
                environment="development",
                auth_mode="development",
                public_demo_mode=True,
                cors_origins="https://demo.example.com",
            )
        )

    with pytest.raises(SecurityConfigurationError):
        validate_security_configuration(
            Settings(
                environment="development",
                auth_mode="development",
                public_demo_mode=True,
                cors_origins="https://demo.example.com",
                approval_signing_secret="strong-demo-approval-secret-1234",
                mcp_auth_token="strong-demo-mcp-secret-1234",
                session_signing_secret="strong-demo-session-secret-1234",
                dev_reviewer_tokens="dev-reviewer-token=ops-lead:reviewer",
            )
        )

    validate_security_configuration(
        Settings(
            environment="development",
            auth_mode="development",
            public_demo_mode=True,
            cors_origins="https://demo.example.com",
            approval_signing_secret="strong-demo-approval-secret-1234",
            mcp_auth_token="strong-demo-mcp-secret-1234",
            session_signing_secret="strong-demo-session-secret-1234",
            dev_reviewer_tokens="rotated-reviewer-demo-secret=ops-lead:reviewer",
        )
    )


def test_public_demo_mode_isolates_visitor_sandboxes_and_blocks_cross_customer_access(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(settings, "public_demo_mode", True)
    monkeypatch.setattr(settings, "approval_signing_secret", "demo-approval-secret-xyz")
    monkeypatch.setattr(settings, "mcp_auth_token", "demo-mcp-token-xyz")
    monkeypatch.setattr(settings, "session_signing_secret", "demo-session-secret-xyz")
    monkeypatch.setattr(
        settings,
        "dev_reviewer_tokens",
        "custom-demo-rev-token-999=ops-lead:reviewer",
    )

    # Unauthenticated visitors cannot enumerate customers or spoof X-Customer-Id
    assert client.get("/api/v1/customers").status_code == 401
    assert (
        client.get("/api/v1/orders", headers={"X-Customer-Id": "any-id"}).status_code
        == 401
    )

    # Visitor A starts isolated sandbox
    sess_a = client.post("/api/v1/auth/demo/session")
    assert sess_a.status_code == 200
    a_id = sess_a.json()["customer_id"]
    a_csrf = sess_a.json()["csrf_token"]

    # Visitor A sees only their own sandbox customer and seeded 3 demo orders
    cust_list_a = client.get("/api/v1/customers")
    assert cust_list_a.status_code == 200
    assert [c["id"] for c in cust_list_a.json()] == [a_id]
    orders_a = client.get(f"/api/v1/orders?customer_id={a_id}")
    assert orders_a.status_code == 200
    assert len(orders_a.json()) == 3
    a_order_num = orders_a.json()[0]["order_number"]

    # Arbitrary customer creation and customer_id impersonation login are blocked
    assert (
        client.post(
            "/api/v1/customers",
            headers={"X-CSRF-Token": a_csrf},
            json={"full_name": "Rogue", "email": "rogue@example.com"},
        ).status_code
        == 403
    )
    assert (
        client.post("/api/v1/auth/customer/login", json={"customer_id": a_id}).status_code
        == 401
    )

    # Visitor B starts a second isolated sandbox; cannot read Visitor A's customer or order
    client.cookies.clear()
    sess_b = client.post("/api/v1/auth/demo/session")
    assert sess_b.status_code == 200
    b_id = sess_b.json()["customer_id"]
    assert b_id != a_id

    cust_list_b = client.get("/api/v1/customers")
    assert [c["id"] for c in cust_list_b.json()] == [b_id]
    assert client.get(f"/api/v1/customers/{a_id}").status_code == 403
    assert client.get(f"/api/v1/orders?customer_id={a_id}").status_code == 403
    assert client.get(f"/api/v1/orders/{a_order_num}").status_code == 403
    assert client.get("/api/v1/agent/executions").status_code == 401


def test_rate_limiter_blocks_burst_and_ignores_untrusted_forwarded_for(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_auth_max_requests", 3)
    app.state.rate_limiter.reset()

    for idx in range(3):
        res = client.get(
            "/api/v1/auth/session",
            headers={"X-Forwarded-For": f"198.51.100.{idx + 1}"},
        )
        assert res.status_code == 200

    blocked = client.get(
        "/api/v1/auth/session",
        headers={"X-Forwarded-For": "198.51.100.99"},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
    assert "Rate limit exceeded" in blocked.json()["detail"]

    # Health check remains accessible even when auth bucket is throttled
    assert client.get("/health").status_code == 200
