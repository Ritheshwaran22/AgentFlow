from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastmcp.exceptions import ToolError
from sqlalchemy.exc import SQLAlchemyError

from app.mcp.client import MCPToolClient
from app.mcp.server import create_mcp_server
from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.models.refund import RefundRecord, RefundStatus
from app.models.subscription import Subscription, SubscriptionStatus


def _seed_data(db_session):
    c1 = Customer(id="cust-1", full_name="Asha Kumar", email="asha@example.com")
    c2 = Customer(id="cust-2", full_name="Ravi Verma", email="ravi@example.com")
    o1 = Order(
        id="ord-1",
        order_number="AC-M1",
        customer_id="cust-1",
        item_name="Keyboard",
        amount=Decimal("1200.00"),
        currency="INR",
        status=OrderStatus.DELIVERED,
        delivered_at=datetime.now(timezone.utc) - timedelta(days=2),
    )
    o2 = Order(
        id="ord-2",
        order_number="AC-M2",
        customer_id="cust-2",
        item_name="Laptop",
        amount=Decimal("45000.00"),
        currency="INR",
        status=OrderStatus.DELIVERED,
        delivered_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    s1 = Subscription(
        id="sub-1",
        subscription_number="SUB-M1",
        customer_id="cust-1",
        plan_name="Pro Monthly",
        amount=Decimal("799.00"),
        currency="INR",
        status=SubscriptionStatus.ACTIVE,
    )
    r1 = RefundRecord(
        id="ref-1",
        order_id="ord-1",
        customer_id="cust-1",
        amount=Decimal("300.00"),
        currency="INR",
        status=RefundStatus.COMPLETED,
        created_at=datetime.now(timezone.utc) - timedelta(days=4),
    )
    db_session.add_all([c1, c2, o1, o2, s1, r1])
    db_session.commit()


def test_mcp_read_tools_and_ownership_enforcement(db_session_factory, db_session):
    _seed_data(db_session)
    mcp_server = create_mcp_server(session_factory=db_session_factory)
    client = MCPToolClient(target=mcp_server)
    try:
        tools = set(client.list_tools())
        assert {
            "get_customer_orders",
            "get_order_details",
            "get_subscription_details",
            "get_refund_history",
            "execute_refund",
            "cancel_subscription",
        }.issubset(tools)

        orders_res = client.call_tool("get_customer_orders", {"customer_id": "cust-1"})
        assert orders_res["customer_exists"] is True
        assert [o["order_number"] for o in orders_res["orders"]] == ["AC-M1"]

        order_ok = client.call_tool(
            "get_order_details", {"customer_id": "cust-1", "order_number": "AC-M1"}
        )
        assert order_ok["found"] is True
        assert order_ok["order"]["order_number"] == "AC-M1"

        # Ownership enforcement: cust-1 cannot read cust-2's order AC-M2
        cross_order = client.call_tool(
            "get_order_details", {"customer_id": "cust-1", "order_number": "AC-M2"}
        )
        assert cross_order["found"] is False
        assert cross_order["ownership_mismatch"] is True
        assert cross_order["order"] is None

        missing_order = client.call_tool(
            "get_order_details", {"customer_id": "cust-1", "order_number": "AC-NONE"}
        )
        assert missing_order["found"] is False
        assert missing_order["ownership_mismatch"] is False

        sub_ok = client.call_tool(
            "get_subscription_details",
            {"customer_id": "cust-1", "subscription_number": "SUB-M1"},
        )
        assert sub_ok["found"] is True
        assert sub_ok["subscription"]["plan_name"] == "Pro Monthly"

        history = client.call_tool(
            "get_refund_history", {"customer_id": "cust-1", "lookback_days": 30}
        )
        assert history["customer_exists"] is True
        assert history["recent_refund_count"] == 1
        assert len(history["refunds"]) == 1
    finally:
        client.close()


def test_mcp_invalid_tool_arguments_rejected(db_session_factory):
    mcp_server = create_mcp_server(session_factory=db_session_factory)
    client = MCPToolClient(target=mcp_server)
    try:
        with pytest.raises(ToolError):
            client.call_tool("get_customer_orders", {"customer_id": ""})

        with pytest.raises(ToolError):
            client.call_tool(
                "get_refund_history", {"customer_id": "cust-1", "lookback_days": 9999}
            )

        with pytest.raises(ToolError):
            client.call_tool(
                "get_order_details",
                {"customer_id": "cust-1", "order_number": "AC-1", "extra": "bad"},
            )
    finally:
        client.close()


def test_mcp_tools_handle_database_failures_safely():
    def broken_session_factory():
        class BrokenSession:
            def get(self, *args, **kwargs):
                raise SQLAlchemyError("simulated DB failure")

            def scalar(self, *args, **kwargs):
                raise SQLAlchemyError("simulated DB failure")

            def scalars(self, *args, **kwargs):
                raise SQLAlchemyError("simulated DB failure")

            def rollback(self):
                pass

            def close(self):
                pass

        return BrokenSession()

    mcp_server = create_mcp_server(session_factory=broken_session_factory)
    client = MCPToolClient(target=mcp_server)
    try:
        orders_res = client.call_tool("get_customer_orders", {"customer_id": "cust-1"})
        assert orders_res["error"] is not None
        assert orders_res["orders"] == []

        refund_res = client.call_tool(
            "execute_refund",
            {
                "thread_id": "t-db-fail",
                "customer_id": "cust-1",
                "order_number": "AC-1",
                "refund_amount": "500.00",
                "policy_decision": {
                    "outcome": "ALLOW",
                    "action_type": "refund",
                    "reason_codes": ["AUTO_REFUND_ELIGIBLE"],
                    "explanation": "ok",
                    "evaluated_at": datetime.now(timezone.utc).isoformat(),
                    "requires_human_approval": False,
                },
            },
        )
        assert refund_res["status"] in ("blocked", "failed")
        assert refund_res["status"] != "succeeded"
    finally:
        client.close()
