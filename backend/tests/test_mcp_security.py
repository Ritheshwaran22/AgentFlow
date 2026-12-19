from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from threading import Barrier, Thread

import pytest
from fastapi.testclient import TestClient
from fastmcp.exceptions import ToolError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.mcp.client import MCPToolClient
from app.mcp.security import sign_approval_proof
from app.mcp.server import create_mcp_server
from app.models.customer import Customer
from app.models.execution import ActionExecution
from app.models.order import Order, OrderStatus
from app.models.refund import RefundRecord
from app.models.subscription import Subscription, SubscriptionStatus
from app.services.agent_service import AgentOrchestrationService


def _seed_security_fixtures(db_session):
    c1 = Customer(id="cust-1", full_name="Asha", email="asha@example.com")
    c2 = Customer(id="cust-2", full_name="Ravi", email="ravi@example.com")
    o_low = Order(
        id="ord-low",
        order_number="AC-SEC-LOW",
        customer_id="cust-1",
        item_name="Mouse",
        amount=Decimal("1000.00"),
        currency="INR",
        status=OrderStatus.DELIVERED,
        delivered_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    o_high = Order(
        id="ord-high",
        order_number="AC-SEC-HIGH",
        customer_id="cust-1",
        item_name="Monitor",
        amount=Decimal("4000.00"),
        currency="INR",
        status=OrderStatus.DELIVERED,
        delivered_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    o_expired = Order(
        id="ord-exp",
        order_number="AC-SEC-EXP",
        customer_id="cust-1",
        item_name="Desk",
        amount=Decimal("1000.00"),
        currency="INR",
        status=OrderStatus.DELIVERED,
        delivered_at=datetime.now(timezone.utc) - timedelta(days=15),
    )
    o_other = Order(
        id="ord-other",
        order_number="AC-SEC-OTHER",
        customer_id="cust-2",
        item_name="Chair",
        amount=Decimal("1000.00"),
        currency="INR",
        status=OrderStatus.DELIVERED,
        delivered_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    s_other = Subscription(
        id="sub-other",
        subscription_number="SUB-SEC-OTHER",
        customer_id="cust-2",
        plan_name="Pro",
        amount=Decimal("799.00"),
        currency="INR",
        status=SubscriptionStatus.ACTIVE,
    )
    db_session.add_all([c1, c2, o_low, o_high, o_expired, o_other, s_other])
    db_session.commit()


def _allow_decision(action_type: str = "refund") -> dict:
    return {
        "outcome": "ALLOW",
        "action_type": action_type,
        "reason_codes": [
            "AUTO_REFUND_ELIGIBLE" if action_type == "refund" else "AUTO_CANCELLATION_ELIGIBLE"
        ],
        "explanation": "Caller claimed ALLOW",
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "requires_human_approval": False,
    }


def _require_approval_decision() -> dict:
    return {
        "outcome": "REQUIRE_APPROVAL",
        "action_type": "refund",
        "reason_codes": ["REFUND_ABOVE_AUTO_LIMIT"],
        "explanation": "Above ₹1500",
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "requires_human_approval": True,
    }


def test_mcp_blocks_unapproved_and_forged_executions(db_session_factory, db_session):
    _seed_security_fixtures(db_session)
    mcp_server = create_mcp_server(session_factory=db_session_factory)
    client = MCPToolClient(target=mcp_server)
    try:
        # 1. Forged ALLOW on expired order -> blocked by fresh PolicyEngine re-evaluation
        expired_forged = client.call_tool(
            "execute_refund",
            {
                "thread_id": "t-sec-1",
                "customer_id": "cust-1",
                "order_number": "AC-SEC-EXP",
                "refund_amount": "500.00",
                "policy_decision": _allow_decision(),
            },
        )
        assert expired_forged["status"] == "blocked"

        # 2. High-value refund without approval -> blocked
        no_approval = client.call_tool(
            "execute_refund",
            {
                "thread_id": "t-sec-2",
                "customer_id": "cust-1",
                "order_number": "AC-SEC-HIGH",
                "refund_amount": "2500.00",
                "policy_decision": _require_approval_decision(),
                "approval_status": "pending",
            },
        )
        assert no_approval["status"] == "blocked"

        # 3. High-value refund with forged approval_status='approved' and fake proof -> blocked
        forged_approval = client.call_tool(
            "execute_refund",
            {
                "thread_id": "t-sec-3",
                "customer_id": "cust-1",
                "order_number": "AC-SEC-HIGH",
                "refund_amount": "2500.00",
                "policy_decision": _allow_decision(),
                "approval_status": "approved",
                "approval_reviewer": "fake-admin",
                "approval_proof": "forged-hmac-signature",
            },
        )
        assert forged_approval["status"] == "blocked"

        # 4. Cross-customer refund & cross-customer cancellation -> blocked
        cross_refund = client.call_tool(
            "execute_refund",
            {
                "thread_id": "t-sec-4",
                "customer_id": "cust-1",
                "order_number": "AC-SEC-OTHER",
                "refund_amount": "500.00",
                "policy_decision": _allow_decision(),
            },
        )
        assert cross_refund["status"] == "blocked"

        cross_cancel = client.call_tool(
            "cancel_subscription",
            {
                "thread_id": "t-sec-5",
                "customer_id": "cust-1",
                "subscription_number": "SUB-SEC-OTHER",
                "policy_decision": _allow_decision("subscription_cancellation"),
            },
        )
        assert cross_cancel["status"] == "blocked"

        # 5. Valid signed proof for exact thread/customer/reviewer succeeds
        valid_proof = sign_approval_proof(
            thread_id="t-sec-valid",
            customer_id="cust-1",
            reviewer_id="ops-lead",
        )
        valid_high = client.call_tool(
            "execute_refund",
            {
                "thread_id": "t-sec-valid",
                "customer_id": "cust-1",
                "order_number": "AC-SEC-HIGH",
                "refund_amount": "2500.00",
                "policy_decision": _require_approval_decision(),
                "approval_status": "approved",
                "approval_reviewer": "ops-lead",
                "approval_proof": valid_proof,
            },
        )
        assert valid_high["status"] == "succeeded"

        # 6. Duplicate execution via MCP -> blocked (by PolicyEngine or idempotency)
        duplicate_high = client.call_tool(
            "execute_refund",
            {
                "thread_id": "t-sec-valid-2",
                "customer_id": "cust-1",
                "order_number": "AC-SEC-HIGH",
                "refund_amount": "2500.00",
                "policy_decision": _require_approval_decision(),
                "approval_status": "approved",
                "approval_reviewer": "ops-lead",
                "approval_proof": sign_approval_proof(
                    thread_id="t-sec-valid-2",
                    customer_id="cust-1",
                    reviewer_id="ops-lead",
                ),
            },
        )
        assert duplicate_high["status"] in ("blocked", "duplicate_blocked")
        assert db_session.query(RefundRecord).count() == 1
    finally:
        client.close()


def test_mcp_concurrent_duplicate_refund_prevented(tmp_path: Path):
    db_path = tmp_path / "mcp_race.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    try:
        with SessionLocal() as seed_db:
            seed_db.add(Customer(id="cust-r", full_name="Race", email="r@example.com"))
            seed_db.add(
                Order(
                    id="ord-r",
                    order_number="AC-MCP-RACE",
                    customer_id="cust-r",
                    item_name="Camera",
                    amount=Decimal("2000.00"),
                    currency="INR",
                    status=OrderStatus.DELIVERED,
                    delivered_at=datetime.now(timezone.utc) - timedelta(days=1),
                )
            )
            seed_db.commit()

        s1 = create_mcp_server(session_factory=SessionLocal)
        s2 = create_mcp_server(session_factory=SessionLocal)
        c1 = MCPToolClient(target=s1)
        c2 = MCPToolClient(target=s2)
        barrier = Barrier(2)
        statuses: list[str] = []

        def run_call(client: MCPToolClient, thread_id: str) -> None:
            barrier.wait(timeout=5)
            res = client.call_tool(
                "execute_refund",
                {
                    "thread_id": thread_id,
                    "customer_id": "cust-r",
                    "order_number": "AC-MCP-RACE",
                    "refund_amount": "800.00",
                    "policy_decision": _allow_decision(),
                },
            )
            statuses.append(res["status"])

        try:
            t1 = Thread(target=run_call, args=(c1, "mcp-race-1"))
            t2 = Thread(target=run_call, args=(c2, "mcp-race-2"))
            t1.start()
            t2.start()
            t1.join(timeout=15)
            t2.join(timeout=15)
        finally:
            c1.close()
            c2.close()

        assert statuses.count("succeeded") == 1
        assert len(statuses) == 2
        with SessionLocal() as verify_db:
            assert verify_db.query(RefundRecord).count() == 1
            assert verify_db.query(ActionExecution).count() == 1
    finally:
        engine.dispose()


def test_unauthorized_mcp_access_rejected_in_memory_and_http(db_session_factory):
    mcp_server = create_mcp_server(session_factory=db_session_factory)

    # 1. In-memory MCP client with invalid token
    bad_client = MCPToolClient(target=mcp_server, mcp_token="wrong-token")
    try:
        with pytest.raises(ToolError):
            bad_client.call_tool("get_customer_orders", {"customer_id": "cust-1"})
    finally:
        bad_client.close()

    # 2. HTTP /mcp transport rejects missing or invalid Bearer token
    http_app = mcp_server.http_app(path="/", transport="streamable-http")
    with TestClient(http_app) as http_client:
        unauth = http_client.post(
            "/",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={"Accept": "application/json, text/event-stream"},
        )
        assert unauth.status_code == 401

        wrong = http_client.post(
            "/",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={
                "Authorization": "Bearer wrong-token",
                "Accept": "application/json, text/event-stream",
            },
        )
        assert wrong.status_code in (401, 403)


def test_langgraph_workflow_uses_mcp_tools_and_reports_execution_failure(
    db_session_factory, db_session, tmp_path: Path, monkeypatch
):
    _seed_security_fixtures(db_session)
    service = AgentOrchestrationService(
        session_factory=db_session_factory,
        checkpoint_db_path=str(tmp_path / "cp_spy.sqlite"),
    )
    called_tools: list[str] = []
    original_call_tool = service.mcp_client.call_tool

    def spy_call_tool(name: str, arguments: dict | None = None) -> dict:
        called_tools.append(name)
        return original_call_tool(name, arguments)

    monkeypatch.setattr(service.mcp_client, "call_tool", spy_call_tool)
    try:
        ok = service.submit_request(
            customer_id="cust-1",
            message="Please refund ₹800 for order AC-SEC-LOW.",
            thread_id="thread-mcp-spy",
        )
        assert ok.status == "completed"
        assert ok.execution_result["overall_status"] == "succeeded"
        assert called_tools == [
            "get_refund_history",
            "get_order_details",
            "execute_refund",
        ]

        # Simulate execution failure from MCP tool -> workflow must not report success
        def fail_execute(name: str, arguments: dict | None = None) -> dict:
            if name == "execute_refund":
                return {
                    "action_type": "refund",
                    "target_identifier": "AC-SEC-HIGH",
                    "status": "failed",
                    "simulated": True,
                    "idempotency_key": "k",
                    "message": "Simulated DB write failure during refund.",
                }
            return original_call_tool(name, arguments)

        monkeypatch.setattr(service.mcp_client, "call_tool", fail_execute)
        res = service.submit_request(
            customer_id="cust-1",
            message="Please refund ₹1200 for order AC-SEC-HIGH.",
            thread_id="thread-mcp-fail",
        )
        assert res.status == "completed"
        assert res.execution_result["overall_status"] == "failed"
        assert "could not be completed" in res.final_response.lower()
    finally:
        service.close()
        _ = settings.dev_mcp_token
