from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.api.agent import get_agent_service
from app.core.auth import (
    SecurityConfigurationError,
    create_session_cookie_token,
    validate_security_configuration,
)
from app.core.config import Settings, settings
from app.db.session import get_db
from app.main import app
from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.services.agent_service import AgentOrchestrationService


def test_production_requires_session_signing_secret():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")

    missing_session_secret = Settings(
        environment="production",
        auth_mode="oidc_jwt",
        oidc_issuer="https://idp.example.com",
        oidc_audience="agentcore-api",
        oidc_public_key_pem=pub_pem,
        mcp_auth_token="prod-mcp-secret",
        approval_signing_secret="prod-approval-secret",
        session_signing_secret="",
    )
    import pytest

    with pytest.raises(SecurityConfigurationError):
        validate_security_configuration(missing_session_secret)


def test_httponly_cookie_login_csrf_ownership_expiry_and_logout(client: TestClient, db_session_factory):
    now = datetime.now(timezone.utc)
    with db_session_factory() as db:
        c1 = Customer(email="cookie.c1@example.com", full_name="Cookie User 1")
        c2 = Customer(email="cookie.c2@example.com", full_name="Cookie User 2")
        db.add_all([c1, c2])
        db.flush()
        o_high = Order(
            order_number="AC-CK-HIGH",
            customer_id=c1.id,
            item_name="Display",
            amount=Decimal("2600.00"),
            currency="INR",
            status=OrderStatus.DELIVERED,
            delivered_at=now - timedelta(days=1),
        )
        o_other = Order(
            order_number="AC-CK-OTHER",
            customer_id=c2.id,
            item_name="Stand",
            amount=Decimal("700.00"),
            currency="INR",
            status=OrderStatus.DELIVERED,
            delivered_at=now - timedelta(days=1),
        )
        db.add_all([o_high, o_other])
        db.commit()
        c1_id, c2_id = c1.id, c2.id

    # 1. Customer logs in via /auth/customer/login -> receives HttpOnly session cookie + CSRF token
    c_login = client.post(
        "/api/v1/auth/customer/login",
        json={"customer_id": c1_id},
    )
    assert c_login.status_code == 200
    c_login_body = c_login.json()
    assert c_login_body["authenticated"] is True
    assert c_login_body["customer_id"] == c1_id
    c_csrf = c_login_body["csrf_token"]

    set_cookie_headers = c_login.headers.get_list("set-cookie")
    cust_cookie_header = next(h for h in set_cookie_headers if "agentcore_customer_session=" in h)
    assert "httponly" in cust_cookie_header.lower()
    assert "samesite=lax" in cust_cookie_header.lower()

    # Cross-customer read rejected cleanly
    assert client.get(f"/api/v1/orders?customer_id={c2_id}").status_code == 403
    assert client.get("/api/v1/agent/reviewer/me").status_code == 401

    # 2. Cookie-authenticated state change WITHOUT X-CSRF-Token is rejected with 403
    no_csrf = client.post(
        "/api/v1/agent/requests",
        json={"customer_id": c1_id, "message": "Refund ₹2600 for AC-CK-HIGH"},
    )
    assert no_csrf.status_code == 403
    assert "CSRF" in no_csrf.json()["detail"]

    # Wrong CSRF token -> 403
    bad_csrf = client.post(
        "/api/v1/agent/requests",
        headers={"X-CSRF-Token": "wrong-csrf-token"},
        json={"customer_id": c1_id, "message": "Refund ₹2600 for AC-CK-HIGH"},
    )
    assert bad_csrf.status_code == 403

    # Foreign Origin header -> 403
    evil_origin = client.post(
        "/api/v1/agent/requests",
        headers={"X-CSRF-Token": c_csrf, "Origin": "https://attacker.example"},
        json={"customer_id": c1_id, "message": "Refund ₹2600 for AC-CK-HIGH"},
    )
    assert evil_origin.status_code == 403

    # Valid CSRF + allowed Origin -> succeeds and pauses at deterministic REQUIRE_APPROVAL
    valid_req = client.post(
        "/api/v1/agent/requests",
        headers={"X-CSRF-Token": c_csrf, "Origin": "http://127.0.0.1:3000"},
        json={"customer_id": c1_id, "message": "Refund ₹2600 for AC-CK-HIGH"},
    )
    assert valid_req.status_code == 200
    assert valid_req.json()["status"] == "awaiting_approval"
    thread_id = valid_req.json()["thread_id"]

    # 3. Reviewer login issues HttpOnly reviewer cookie (raw secret token NOT returned in body)
    r_login = client.post(
        "/api/v1/auth/reviewer/login",
        json={"token": "dev-reviewer-token"},
    )
    assert r_login.status_code == 200
    r_body = r_login.json()
    assert r_body["reviewer_id"] == "ops-lead"
    assert "dev-reviewer-token" not in r_login.text
    r_csrf = r_body["csrf_token"]

    rev_cookie_hdr = next(
        h for h in r_login.headers.get_list("set-cookie") if "agentcore_reviewer_session=" in h
    )
    assert "httponly" in rev_cookie_hdr.lower()

    # Verify /auth/session exposes metadata without exposing tokens
    sess = client.get("/api/v1/auth/session")
    assert sess.status_code == 200
    assert sess.json()["reviewer"]["reviewer_id"] == "ops-lead"
    assert "dev-reviewer-token" not in sess.text

    # Reviewer approval WITHOUT CSRF fails with 403
    assert (
        client.post(
            f"/api/v1/agent/threads/{thread_id}/approval",
            json={"approved": True, "notes": "no csrf"},
        ).status_code
        == 403
    )

    # Reviewer approval WITH CSRF executes refund
    approved = client.post(
        f"/api/v1/agent/threads/{thread_id}/approval",
        headers={"X-CSRF-Token": r_csrf},
        json={"approved": True, "notes": "Verified via HttpOnly session"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "completed"
    assert approved.json()["execution_result"]["overall_status"] == "succeeded"

    # 4. Logout without CSRF rejected (403); logout with CSRF clears HttpOnly cookie
    assert client.post("/api/v1/auth/reviewer/logout").status_code == 403
    logout_ok = client.post(
        "/api/v1/auth/reviewer/logout",
        headers={"X-CSRF-Token": r_csrf},
    )
    assert logout_ok.status_code == 200
    assert client.get("/api/v1/agent/reviewer/me").status_code == 401


def test_expired_and_tampered_cookie_sessions_rejected(
    db_session_factory, tmp_path: Path, monkeypatch
):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")

    monkeypatch.setattr(settings, "auth_mode", "oidc_jwt")
    monkeypatch.setattr(settings, "oidc_issuer", "https://auth.cookie.test")
    monkeypatch.setattr(settings, "oidc_audience", "agentcore-api")
    monkeypatch.setattr(settings, "oidc_public_key_pem", pub_pem)
    monkeypatch.setattr(settings, "oidc_algorithms", "RS256")
    monkeypatch.setattr(settings, "session_signing_secret", "cookie-test-signing-secret")
    monkeypatch.setattr(settings, "checkpoint_db_path", str(tmp_path / "ck_exp.sqlite"))

    service = AgentOrchestrationService(
        session_factory=db_session_factory,
        checkpoint_db_path=str(tmp_path / "ck_exp_agent.sqlite"),
        app_settings=settings,
    )
    app.dependency_overrides[get_db] = lambda: (yield from [db_session_factory()][0:1])

    def _get_db_override():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _get_db_override
    app.dependency_overrides[get_agent_service] = lambda: service

    try:
        with TestClient(app) as test_client:
            # Expired session cookie rejected with 401
            expired_cookie, _ = create_session_cookie_token(
                kind="reviewer",
                subject="ops-exp",
                role="reviewer",
                reviewer_id="ops-exp",
                origin_auth_method="oidc_jwt",
                csrf_token="csrf-123456789012345678901234",
                token_exp=int(time.time()) - 10,
                app_settings=settings,
            )
            test_client.cookies.set(settings.cookie_reviewer_name, expired_cookie)
            exp_res = test_client.get("/api/v1/agent/reviewer/me")
            assert exp_res.status_code == 401

            # Tampered cookie rejected with 401
            test_client.cookies.set(settings.cookie_reviewer_name, f"{expired_cookie}tamper")
            assert test_client.get("/api/v1/agent/reviewer/me").status_code == 401

            # Valid OIDC reviewer login binds cookie expiration to JWT exp
            now_ts = int(time.time())
            oidc_token = jwt.encode(
                {
                    "sub": "ops-oidc-cookie",
                    "roles": ["reviewer"],
                    "iss": "https://auth.cookie.test",
                    "aud": "agentcore-api",
                    "iat": now_ts,
                    "exp": now_ts + 120,
                },
                private_key,
                algorithm="RS256",
            )
            test_client.cookies.clear()
            ok_login = test_client.post(
                "/api/v1/auth/reviewer/login",
                json={"token": oidc_token},
            )
            assert ok_login.status_code == 200
            assert test_client.get("/api/v1/agent/reviewer/me").status_code == 200
    finally:
        app.dependency_overrides.clear()
        service.close()


def test_dev_reviewer_and_admin_token_login_roles_and_dashboard_access(
    client: TestClient, db_session_factory
):
    now = datetime.now(timezone.utc)
    with db_session_factory() as db:
        cust = Customer(
            id="ops-cust-1",
            email="revflow@example.com",
            full_name="Reviewer Flow User",
        )
        self_cust = Customer(
            id="ops-lead",
            email="selflead@example.com",
            full_name="Self Approval Check",
        )
        db.add_all([cust, self_cust])
        db.flush()
        order = Order(
            order_number="AC-REV-2400",
            customer_id=cust.id,
            item_name="Desk Chair",
            amount=Decimal("2400.00"),
            currency="INR",
            status=OrderStatus.DELIVERED,
            delivered_at=now - timedelta(days=1),
        )
        self_order = Order(
            order_number="AC-SELF-2400",
            customer_id=self_cust.id,
            item_name="Desk Mat",
            amount=Decimal("2400.00"),
            currency="INR",
            status=OrderStatus.DELIVERED,
            delivered_at=now - timedelta(days=1),
        )
        db.add_all([order, self_order])
        db.commit()

    # Seed paused approval-required workflows
    paused = client.post(
        "/api/v1/agent/requests",
        headers={"X-Customer-Id": "ops-cust-1"},
        json={"customer_id": "ops-cust-1", "message": "Refund ₹2400 for AC-REV-2400"},
    )
    assert paused.status_code == 200 and paused.json()["status"] == "awaiting_approval"
    thread_id = paused.json()["thread_id"]

    self_paused = client.post(
        "/api/v1/agent/requests",
        headers={"X-Customer-Id": "ops-lead"},
        json={"customer_id": "ops-lead", "message": "Refund ₹2400 for AC-SELF-2400"},
    )
    assert self_paused.status_code == 200 and self_paused.json()["status"] == "awaiting_approval"
    self_thread_id = self_paused.json()["thread_id"]

    # Missing/whitespace token and unauthenticated dashboard/approval calls are rejected (401)
    assert client.get("/api/v1/agent/reviewer/me").status_code == 401
    assert client.get("/api/v1/agent/executions").status_code == 401
    assert client.post("/api/v1/auth/reviewer/login", json={"token": "   "}).status_code == 401
    assert (
        client.post(
            f"/api/v1/agent/threads/{thread_id}/approval",
            json={"approved": True},
        ).status_code
        == 401
    )

    # Customer cookie cannot authorize approval (401 missing reviewer cookie)
    c_login = client.post("/api/v1/auth/customer/login", json={"customer_id": "ops-cust-1"})
    assert c_login.status_code == 200
    assert (
        client.post(
            f"/api/v1/agent/threads/{thread_id}/approval",
            headers={"X-CSRF-Token": c_login.json()["csrf_token"]},
            json={"approved": True},
        ).status_code
        == 401
    )
    client.cookies.clear()

    # Invalid token rejected (403)
    bad_login = client.post("/api/v1/auth/reviewer/login", json={"token": "not-a-valid-token"})
    assert bad_login.status_code == 403
    assert "not an authorized reviewer" in bad_login.json()["detail"].lower()
    assert (
        client.get(
            "/api/v1/agent/reviewer/me",
            headers={"X-Reviewer-Token": "not-a-valid-token"},
        ).status_code
        == 403
    )

    # Valid reviewer token login (even with surrounding whitespace) assigns reviewer role
    rev_login = client.post(
        "/api/v1/auth/reviewer/login",
        json={"token": "  dev-reviewer-token  "},
    )
    assert rev_login.status_code == 200
    rev_data = rev_login.json()
    assert rev_data["authenticated"] is True
    assert rev_data["reviewer_id"] == "ops-lead"
    assert rev_data["role"] == "reviewer"
    rev_csrf = rev_data["csrf_token"]

    # Subsequent dashboard GETs and protected approval POST succeed with localhost Origin + CSRF
    assert client.get("/api/v1/agent/reviewer/me").json() == {
        "reviewer_id": "ops-lead",
        "role": "reviewer",
    }
    assert client.get("/api/v1/agent/threads?status=awaiting_approval").status_code == 200
    assert client.get("/api/v1/agent/threads").status_code == 200
    assert client.get("/api/v1/agent/executions").status_code == 200
    assert client.get(f"/api/v1/agent/traces/{thread_id}").status_code == 200
    assert client.get("/api/v1/agent/evaluations/latest").status_code == 200

    # Self-approval prevention still rejects ops-lead approving ops-lead's thread (403)
    self_res = client.post(
        f"/api/v1/agent/threads/{self_thread_id}/approval",
        headers={"X-CSRF-Token": rev_csrf, "Origin": "http://localhost:3000"},
        json={"approved": True, "notes": "self attempt"},
    )
    assert self_res.status_code == 403

    # Approving another customer's thread via localhost Origin + cookie + CSRF succeeds
    ok_approve = client.post(
        f"/api/v1/agent/threads/{thread_id}/approval",
        headers={"X-CSRF-Token": rev_csrf, "Origin": "http://localhost:3000"},
        json={"approved": True, "notes": "Verified from localhost dashboard"},
    )
    assert ok_approve.status_code == 200
    assert ok_approve.json()["execution_result"]["overall_status"] == "succeeded"

    # Logout revokes reviewer cookie session
    assert (
        client.post(
            "/api/v1/auth/reviewer/logout",
            headers={"X-CSRF-Token": rev_csrf, "Origin": "http://localhost:3000"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/agent/executions").status_code == 401

    # Valid admin token login parses second comma-separated entry and assigns admin role
    client.cookies.clear()
    admin_login = client.post(
        "/api/v1/auth/reviewer/login",
        json={"token": "dev-admin-token"},
    )
    assert admin_login.status_code == 200
    admin_data = admin_login.json()
    assert admin_data["reviewer_id"] == "sec-admin"
    assert admin_data["role"] == "admin"
    assert client.get("/api/v1/agent/reviewer/me").json() == {
        "reviewer_id": "sec-admin",
        "role": "admin",
    }
    assert client.get("/api/v1/agent/executions").status_code == 200

