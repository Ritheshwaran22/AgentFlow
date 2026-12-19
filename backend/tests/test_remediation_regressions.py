from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.agent import get_agent_service
from app.core.auth import (
    SecurityConfigurationError,
    cleanup_expired_revocations,
    validate_security_configuration,
)
from app.core.config import Settings, settings
from app.db.seed_demo import seed_demo_data
from app.db.session import get_db
from app.main import app
from app.mcp.security import sign_approval_proof
from app.models.customer import Customer
from app.models.execution import ActionExecution
from app.models.order import Order, OrderStatus
from app.models.refund import RefundRecord
from app.models.revoked_session import RevokedSession
from app.models.trace import WorkflowTrace
from app.policy.types import ActionType, ActorRole, PolicyActor, PolicyDecision, PolicyOutcome
from app.services.agent_service import AgentOrchestrationService


def _make_customer_and_order(
    db_session_factory,
    *,
    email: str = "clock@example.com",
    order_number: str = "AC-CLK-100",
    amount: str = "2500.00",
    days_ago: int = 6,
    now_utc: datetime | None = None,
) -> tuple[str, str]:
    now = now_utc or datetime.now(timezone.utc)
    with db_session_factory() as db:
        customer = Customer(full_name="Clock Tester", email=email)
        db.add(customer)
        db.flush()
        order = Order(
            order_number=order_number,
            customer_id=customer.id,
            item_name="Studio Monitor",
            amount=Decimal(amount),
            currency="INR",
            status=OrderStatus.DELIVERED,
            delivered_at=now - timedelta(days=days_ago),
        )
        db.add(order)
        db.commit()
        return customer.id, order.id


def test_delayed_approval_blocked_when_return_window_expires_before_execution(
    db_session_factory, tmp_path: Path
):
    """Server-time re-evaluation rejects delayed approval once 7-day window passes."""
    t0 = datetime.now(timezone.utc)
    clock_state = {"now": t0}

    cust_id, order_id = _make_customer_and_order(
        db_session_factory,
        email="delayed-expired@example.com",
        order_number="AC-DELAY-EXP",
        amount="2500.00",
        days_ago=6,
        now_utc=t0,
    )

    svc = AgentOrchestrationService(
        session_factory=db_session_factory,
        checkpoint_db_path=str(tmp_path / "ck_delay_exp.sqlite"),
        clock=lambda: clock_state["now"],
    )
    try:
        # Submitted at day 6 with an explicit stale evaluated_at -> eligible for human review
        paused = svc.submit_request(
            customer_id=cust_id,
            message="Please refund ₹2500 for order AC-DELAY-EXP damaged speaker",
            actor=PolicyActor(role=ActorRole.CUSTOMER, actor_id=cust_id, is_authenticated=True),
            evaluated_at=t0,
        )
        assert paused.status == "awaiting_approval"

        # Two days pass while awaiting reviewer action -> now Day 8 (> 7 days since delivery)
        clock_state["now"] = t0 + timedelta(days=2)

        resumed = svc.resume_approval(
            thread_id=paused.thread_id,
            approved=True,
            reviewer="ops-lead",
            notes="Delayed approval after window expired",
        )
        assert resumed.status == "completed"
        assert resumed.execution_result is not None
        assert resumed.execution_result["overall_status"] == "blocked"
        assert "7-day return window" in (resumed.execution_result["error"] or "")

        with db_session_factory() as db:
            order = db.get(Order, order_id)
            assert order is not None
            assert order.status == OrderStatus.DELIVERED
            assert db.scalar(select(func.count(RefundRecord.id))) == 0
            assert db.scalar(select(func.count(ActionExecution.id))) == 0
    finally:
        svc.close()


def test_delayed_approval_succeeds_within_window_and_ignores_stale_caller_timestamp(
    db_session_factory, tmp_path: Path
):
    """Valid delayed approval within 7 days succeeds; direct MCP ignores stale evaluated_at."""
    t0 = datetime.now(timezone.utc)
    clock_state = {"now": t0}

    cust_id, order_id = _make_customer_and_order(
        db_session_factory,
        email="delayed-ok@example.com",
        order_number="AC-DELAY-OK",
        amount="2500.00",
        days_ago=6,
        now_utc=t0,
    )

    svc = AgentOrchestrationService(
        session_factory=db_session_factory,
        checkpoint_db_path=str(tmp_path / "ck_delay_ok.sqlite"),
        clock=lambda: clock_state["now"],
    )
    try:
        paused = svc.submit_request(
            customer_id=cust_id,
            message="Please refund ₹2500 for order AC-DELAY-OK",
            actor=PolicyActor(role=ActorRole.CUSTOMER, actor_id=cust_id, is_authenticated=True),
            evaluated_at=t0,
        )
        assert paused.status == "awaiting_approval"

        # Half a day later -> Day 6.5 (still within 7-day window), and issue proof near expiry check
        clock_state["now"] = t0 + timedelta(hours=12)
        resumed = svc.resume_approval(
            thread_id=paused.thread_id,
            approved=True,
            reviewer="ops-lead",
            notes="Timely approval",
        )
        assert resumed.status == "completed"
        assert resumed.execution_result is not None
        assert resumed.execution_result["overall_status"] == "succeeded"

        # Now verify direct MCP call with forged backdated evaluated_at=t0 is still evaluated at server clock (Day 9)
        cust2_id, _ = _make_customer_and_order(
            db_session_factory,
            email="forged-ts@example.com",
            order_number="AC-FORGED-TS",
            amount="1200.00",
            days_ago=6,
            now_utc=t0,
        )
        clock_state["now"] = t0 + timedelta(days=3)  # Day 9
        stale_decision = PolicyDecision(
            outcome=PolicyOutcome.ALLOW,
            action_type=ActionType.REFUND,
            reason_codes=[],
            explanation="Stale decision",
            evaluated_at=t0,
            requires_human_approval=False,
        ).model_dump(mode="json")
        mcp_res = svc.mcp_client.call_tool(
            "execute_refund",
            {
                "thread_id": "thread-forged-ts",
                "customer_id": cust2_id,
                "order_number": "AC-FORGED-TS",
                "refund_amount": "1200.00",
                "currency": "INR",
                "policy_decision": stale_decision,
                "evaluated_at": t0.isoformat(),
            },
        )
        assert mcp_res["status"] == "blocked"
        assert "7-day return window" in mcp_res["message"]
        with db_session_factory() as db:
            assert db.scalar(select(func.count(RefundRecord.id))) == 1  # Only AC-DELAY-OK
            assert db.get(Order, order_id).status == OrderStatus.REFUNDED
    finally:
        svc.close()


def test_expired_approval_proof_ttl_blocked_against_server_clock(
    db_session_factory, tmp_path: Path
):
    t0 = datetime.now(timezone.utc)
    clock_state = {"now": t0 + timedelta(minutes=15)}  # Server clock is 15m later

    cust_id, _ = _make_customer_and_order(
        db_session_factory,
        email="proof-ttl@example.com",
        order_number="AC-PROOF-TTL",
        amount="2500.00",
        days_ago=2,
        now_utc=t0,
    )
    svc = AgentOrchestrationService(
        session_factory=db_session_factory,
        checkpoint_db_path=str(tmp_path / "ck_proof_ttl.sqlite"),
        clock=lambda: clock_state["now"],
    )
    try:
        stale_proof = sign_approval_proof(
            thread_id="thread-proof-ttl",
            customer_id=cust_id,
            reviewer_id="ops-lead",
            ttl_seconds=300,
        )
        decision = PolicyDecision(
            outcome=PolicyOutcome.REQUIRE_APPROVAL,
            action_type=ActionType.REFUND,
            reason_codes=[],
            explanation="Needs review",
            evaluated_at=t0,
            requires_human_approval=True,
        ).model_dump(mode="json")
        res = svc.mcp_client.call_tool(
            "execute_refund",
            {
                "thread_id": "thread-proof-ttl",
                "customer_id": cust_id,
                "order_number": "AC-PROOF-TTL",
                "refund_amount": "2500.00",
                "currency": "INR",
                "policy_decision": decision,
                "approval_status": "approved",
                "approval_reviewer": "ops-lead",
                "approval_proof": stale_proof,
            },
        )
        assert res["status"] == "blocked"
        assert "expired" in res["message"].lower()
    finally:
        svc.close()


def test_server_side_session_revocation_persists_across_logout_and_restart(
    db_session_factory, tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(settings, "checkpoint_db_path", str(tmp_path / "ck_rev1.sqlite"))
    svc1 = AgentOrchestrationService(
        session_factory=db_session_factory,
        checkpoint_db_path=str(tmp_path / "ck_rev1_agent.sqlite"),
    )

    def _get_db_override():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _get_db_override
    app.dependency_overrides[get_agent_service] = lambda: svc1

    try:
        with TestClient(app) as client:
            # 1. Reviewer logs in, captures raw cookie, then logs out
            r_login = client.post(
                "/api/v1/auth/reviewer/login",
                json={"token": "dev-reviewer-token"},
            )
            assert r_login.status_code == 200
            r_csrf = r_login.json()["csrf_token"]
            captured_rev_cookie = client.cookies.get(settings.cookie_reviewer_name)
            assert captured_rev_cookie

            logout = client.post(
                "/api/v1/auth/reviewer/logout",
                headers={"X-CSRF-Token": r_csrf},
            )
            assert logout.status_code == 200

            # Replay captured reviewer cookie -> MUST fail with 401
            client.cookies.set(settings.cookie_reviewer_name, captured_rev_cookie)
            assert client.get("/api/v1/agent/reviewer/me").status_code == 401
            sess = client.get("/api/v1/auth/session")
            assert sess.status_code == 200
            assert sess.json()["reviewer"] is None

            # 2. Customer login + logout + replay rejection
            cust_id, _ = _make_customer_and_order(
                db_session_factory,
                email="revoked-cust@example.com",
                order_number="AC-REV-1",
            )
            c_login = client.post(
                "/api/v1/auth/customer/login",
                json={"customer_id": cust_id},
            )
            assert c_login.status_code == 200
            c_csrf = c_login.json()["csrf_token"]
            captured_cust_cookie = client.cookies.get(settings.cookie_customer_name)
            assert captured_cust_cookie

            c_logout = client.post(
                "/api/v1/auth/customer/logout",
                headers={"X-CSRF-Token": c_csrf},
            )
            assert c_logout.status_code == 200

            client.cookies.set(settings.cookie_customer_name, captured_cust_cookie)
            assert (
                client.post(
                    "/api/v1/policy/evaluate",
                    headers={"X-CSRF-Token": c_csrf},
                    json={
                        "action_type": "refund",
                        "customer_id": cust_id,
                        "order_number": "AC-REV-1",
                        "refund_amount": "500.00",
                    },
                ).status_code
                == 401
            )
    finally:
        svc1.close()

    # 3. Simulated backend restart with fresh AgentOrchestrationService
    svc2 = AgentOrchestrationService(
        session_factory=db_session_factory,
        checkpoint_db_path=str(tmp_path / "ck_rev1_agent.sqlite"),
    )
    app.dependency_overrides[get_agent_service] = lambda: svc2
    try:
        with TestClient(app) as client2:
            client2.cookies.set(settings.cookie_reviewer_name, captured_rev_cookie)
            assert client2.get("/api/v1/agent/reviewer/me").status_code == 401

        # 4. Expired revocations are cleaned safely without removing active ones
        with db_session_factory() as db:
            db.add(
                RevokedSession(
                    sid="expired-sid-row",
                    kind="customer",
                    expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
                )
            )
            db.commit()
            removed = cleanup_expired_revocations(db)
            assert removed >= 1
            assert db.get(RevokedSession, "expired-sid-row") is None
            assert db.scalar(select(func.count(RevokedSession.sid))) >= 2
    finally:
        app.dependency_overrides.clear()
        svc2.close()


def test_security_headers_and_cors_hardening(client, monkeypatch):
    # Preflight from trusted origin exposes strict methods/headers
    preflight = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, X-CSRF-Token",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert preflight.headers.get("access-control-allow-credentials") == "true"
    allowed_methods = preflight.headers.get("access-control-allow-methods", "")
    assert "*" not in allowed_methods
    assert "DELETE" not in allowed_methods

    # Untrusted origin never receives ACAO
    evil_preflight = client.options(
        "/api/v1/health",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert evil_preflight.headers.get("access-control-allow-origin") is None

    # Security headers present on JSON API and /docs
    health = client.get("/health")
    assert health.status_code == 200
    assert health.headers.get("x-content-type-options") == "nosniff"
    assert health.headers.get("x-frame-options") == "DENY"
    assert health.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "default-src 'none'" in (health.headers.get("content-security-policy") or "")
    assert health.headers.get("strict-transport-security") is None

    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "cdn.jsdelivr.net" in (docs.headers.get("content-security-policy") or "")

    # Production mode adds HSTS
    monkeypatch.setattr(settings, "environment", "production")
    prod_health = client.get("/health")
    assert (
        prod_health.headers.get("strict-transport-security")
        == "max-age=31536000; includeSubDomains"
    )


def test_production_security_configuration_validation():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")

    # Valid production config passes
    valid_prod = Settings(
        environment="production",
        auth_mode="oidc_jwt",
        oidc_issuer="https://idp.example.com",
        oidc_audience="agentcore-api",
        oidc_public_key_pem=pub_pem,
        oidc_algorithms="RS256",
        approval_signing_secret="prod-approval-secret-999",
        mcp_auth_token="prod-mcp-token-999",
        session_signing_secret="prod-session-secret-999",
        cors_origins="https://app.example.com",
    )
    validate_security_configuration(valid_prod)

    # Reject dev fallback in prod
    with pytest.raises(SecurityConfigurationError):
        validate_security_configuration(Settings(environment="production", auth_mode="development"))

    # Reject 'none' algorithm anywhere
    with pytest.raises(SecurityConfigurationError):
        validate_security_configuration(
            valid_prod.model_copy(update={"oidc_algorithms": "RS256,none"})
        )

    # Reject wildcard CORS in prod
    with pytest.raises(SecurityConfigurationError):
        validate_security_configuration(
            valid_prod.model_copy(update={"cors_origins": "*"})
        )

    # Reject SameSite=none without Secure in development
    with pytest.raises(SecurityConfigurationError):
        validate_security_configuration(
            Settings(environment="development", cookie_samesite="none", cookie_secure=False)
        )


def test_thread_listing_pagination_filtering_ordering_and_single_query(
    client, db_session_factory, monkeypatch
):
    c1 = client.post("/api/v1/customers", json={"full_name": "C1", "email": "c1-page@example.com"}).json()["id"]
    c2 = client.post("/api/v1/customers", json={"full_name": "C2", "email": "c2-page@example.com"}).json()["id"]
    c3 = client.post("/api/v1/customers", json={"full_name": "C3", "email": "c3-page@example.com"}).json()["id"]
    c4 = client.post("/api/v1/customers", json={"full_name": "C4", "email": "c4-page@example.com"}).json()["id"]
    done_owners = [c1, c1, c2, c2, c3, c3, c4]

    # Create 8 awaiting-approval + 7 completed threads
    for idx in range(8):
        num = f"AC-PG-WAIT-{idx}"
        owner = c1 if idx < 5 else c2
        client.post(
            "/api/v1/orders",
            json={
                "order_number": num,
                "customer_id": owner,
                "item_name": f"Item {idx}",
                "amount": "2500.00",
                "currency": "INR",
                "status": "delivered",
                "delivered_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            },
        )
        r = client.post(
            "/api/v1/agent/requests",
            headers={"X-Customer-Id": owner},
            json={
                "customer_id": owner,
                "message": f"Refund ₹2500 for order {num} please",
            },
        )
        assert r.status_code == 200
        assert r.json()["status"] == "awaiting_approval"

    for idx in range(7):
        num = f"AC-PG-DONE-{idx}"
        owner = done_owners[idx]
        client.post(
            "/api/v1/orders",
            json={
                "order_number": num,
                "customer_id": owner,
                "item_name": f"Small {idx}",
                "amount": "900.00",
                "currency": "INR",
                "status": "delivered",
                "delivered_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            },
        )
        r = client.post(
            "/api/v1/agent/requests",
            headers={"X-Customer-Id": owner},
            json={
                "customer_id": owner,
                "message": f"Refund ₹900 for order {num} please",
            },
        )
        assert r.status_code == 200
        assert r.json()["status"] == "completed"

    with db_session_factory() as db:
        assert db.scalar(select(func.count(WorkflowTrace.id))) == 15

    # Ensure list_threads does NOT call graph.get_state (O(1) summary query)
    svc = app.state.agent_service
    monkeypatch.setattr(
        svc.graph,
        "get_state",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("N+1 get_state scan triggered!")),
    )

    headers = {"X-Reviewer-Token": "dev-reviewer-token"}
    page1 = client.get("/api/v1/agent/threads?limit=5&offset=0", headers=headers)
    page2 = client.get("/api/v1/agent/threads?limit=5&offset=5", headers=headers)
    page3 = client.get("/api/v1/agent/threads?limit=5&offset=10", headers=headers)
    assert page1.status_code == 200 and len(page1.json()) == 5
    assert page2.status_code == 200 and len(page2.json()) == 5
    assert page3.status_code == 200 and len(page3.json()) == 5

    all_ids = [t["thread_id"] for t in page1.json() + page2.json() + page3.json()]
    assert len(set(all_ids)) == 15

    awaiting = client.get("/api/v1/agent/threads?status=awaiting_approval&limit=50", headers=headers)
    assert awaiting.status_code == 200 and len(awaiting.json()) == 8

    completed_c2 = client.get(
        f"/api/v1/agent/threads?customer_id={c2}&status=completed&limit=50",
        headers={"X-Customer-Id": c2},
    )
    assert completed_c2.status_code == 200 and len(completed_c2.json()) == 2

    over_limit = client.get("/api/v1/agent/threads?limit=201", headers=headers)
    assert over_limit.status_code == 422


def test_seed_demo_refuses_production(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "environment", "production")
    assert seed_demo_data() == 1
