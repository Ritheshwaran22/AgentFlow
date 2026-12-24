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
    monkeypatch.setattr(app.state.agent_service.mcp_client, "_mcp_token", "demo-mcp-token-xyz")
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

    # Visitor A sees only their own sandbox customer and seeded 7 demo orders,
    # active + cancelled subscriptions, and preloaded workflow states.
    cust_list_a = client.get("/api/v1/customers")
    assert cust_list_a.status_code == 200
    assert [c["id"] for c in cust_list_a.json()] == [a_id]
    orders_a = client.get(f"/api/v1/orders?customer_id={a_id}")
    assert orders_a.status_code == 200
    assert len(orders_a.json()) == 7
    a_order_num = orders_a.json()[0]["order_number"]

    subs_a = client.get(f"/api/v1/subscriptions?customer_id={a_id}")
    assert subs_a.status_code == 200
    sub_statuses_a = {s["status"] for s in subs_a.json()}
    assert {"active", "cancelled"}.issubset(sub_statuses_a)

    threads_a = client.get(f"/api/v1/agent/threads?customer_id={a_id}")
    assert threads_a.status_code == 200
    threads_a_json = threads_a.json()
    assert len(threads_a_json) == 4
    assert any(t["status"] == "awaiting_approval" for t in threads_a_json)
    assert any(t["approval_status"] == "approved" for t in threads_a_json)
    assert any(t["approval_status"] == "rejected" for t in threads_a_json)
    assert any(
        t["status"] == "completed" and t["approval_status"] == "not_required"
        for t in threads_a_json
    )
    a_thread_id = threads_a_json[0]["thread_id"]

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

    # Visitor A can safely restore their isolated sample sandbox (CSRF-protected)
    assert client.post("/api/v1/auth/demo/reset", json={"persona": "rohan"}).status_code == 403
    reset_a = client.post(
        "/api/v1/auth/demo/reset",
        headers={"X-CSRF-Token": a_csrf},
        json={"persona": "rohan"},
    )
    assert reset_a.status_code == 200
    a_id_new = reset_a.json()["customer_id"]
    assert a_id_new != a_id
    assert client.get(f"/api/v1/customers/{a_id}").status_code == 403
    assert client.get(f"/api/v1/orders/{a_order_num}").status_code == 404
    assert client.get(f"/api/v1/agent/threads/{a_thread_id}").status_code == 404
    a_new_order_num = client.get(f"/api/v1/orders?customer_id={a_id_new}").json()[0]["order_number"]
    a_new_thread_id = client.get(
        f"/api/v1/agent/threads?customer_id={a_id_new}"
    ).json()[0]["thread_id"]

    # Visitor B starts a second isolated sandbox; cannot read Visitor A's customer, order, or thread
    client.cookies.clear()
    sess_b = client.post("/api/v1/auth/demo/session")
    assert sess_b.status_code == 200
    b_id = sess_b.json()["customer_id"]
    assert b_id not in (a_id, a_id_new)

    cust_list_b = client.get("/api/v1/customers")
    assert [c["id"] for c in cust_list_b.json()] == [b_id]
    assert client.get(f"/api/v1/customers/{a_id_new}").status_code == 403
    assert client.get(f"/api/v1/orders?customer_id={a_id_new}").status_code == 403
    assert client.get(f"/api/v1/orders/{a_new_order_num}").status_code == 403
    assert client.get(f"/api/v1/agent/threads?customer_id={a_id_new}").status_code == 403
    assert client.get(f"/api/v1/agent/threads/{a_new_thread_id}").status_code == 403
    assert client.get("/api/v1/agent/executions").status_code == 401
    assert client.post("/api/v1/agent/demo/restore").status_code == 401


def test_reviewer_can_restore_baseline_demo_dataset_without_affecting_visitors(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(settings, "public_demo_mode", True)
    monkeypatch.setattr(settings, "rate_limit_enabled", False)
    monkeypatch.setattr(settings, "approval_signing_secret", "strong-demo-approval-secret-1234")
    monkeypatch.setattr(settings, "mcp_auth_token", "strong-demo-mcp-secret-1234")
    monkeypatch.setattr(
        app.state.agent_service.mcp_client, "_mcp_token", "strong-demo-mcp-secret-1234"
    )
    monkeypatch.setattr(settings, "session_signing_secret", "strong-demo-session-secret-1234")
    monkeypatch.setattr(
        settings,
        "dev_reviewer_tokens",
        "custom-rev-tok=ops-lead:reviewer,custom-adm-tok=sec-admin:admin",
    )

    visitor = client.post("/api/v1/auth/demo/session")
    assert visitor.status_code == 200
    visitor_id = visitor.json()["customer_id"]

    client.cookies.clear()
    rev_login = client.post(
        "/api/v1/auth/reviewer/login",
        json={"token": "custom-rev-tok"},
    )
    assert rev_login.status_code == 200
    rev_csrf = rev_login.json()["csrf_token"]

    restore_res = client.post(
        "/api/v1/agent/demo/restore",
        headers={"X-CSRF-Token": rev_csrf},
    )
    assert restore_res.status_code == 200
    assert restore_res.json()["restored"] is True
    assert restore_res.json()["baseline_threads"] == 6

    all_threads = client.get("/api/v1/agent/threads").json()
    by_id = {t["thread_id"]: t for t in all_threads if t["thread_id"].startswith("DEMO-THREAD-")}
    assert {
        "DEMO-THREAD-PENDING-1",
        "DEMO-THREAD-PENDING-2",
        "DEMO-THREAD-APPROVED-1",
        "DEMO-THREAD-REJECTED-1",
        "DEMO-THREAD-COMPLETED-1",
        "DEMO-THREAD-CANCELLED-1",
    }.issubset(set(by_id))
    assert by_id["DEMO-THREAD-PENDING-1"]["status"] == "awaiting_approval"
    assert by_id["DEMO-THREAD-PENDING-1"]["policy_decision"]["outcome"] == "REQUIRE_APPROVAL"
    assert by_id["DEMO-THREAD-APPROVED-1"]["approval_status"] == "approved"
    assert by_id["DEMO-THREAD-REJECTED-1"]["approval_status"] == "rejected"
    assert by_id["DEMO-THREAD-COMPLETED-1"]["status"] == "completed"
    assert by_id["DEMO-THREAD-COMPLETED-1"]["policy_decision"]["outcome"] == "ALLOW"
    assert by_id["DEMO-THREAD-CANCELLED-1"]["status"] == "completed"
    executions = client.get("/api/v1/agent/executions").json()
    assert len(executions) >= 3
    # Visitor sandbox remains intact after baseline restore
    assert client.get(f"/api/v1/customers/{visitor_id}").status_code == 200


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
