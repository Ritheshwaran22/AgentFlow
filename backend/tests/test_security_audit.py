from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from threading import Barrier, Thread

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.customer import Customer
from app.models.execution import ActionExecution, ExecutionStatus
from app.models.order import Order, OrderStatus
from app.models.refund import RefundRecord, RefundStatus
from app.policy.types import (
    ActionType,
    PolicyDecision,
    PolicyOutcome,
    ProposedAction,
    ReasonCode,
)
from app.services.execution_service import SimulatedExecutionService


def test_db_unique_constraints_enforce_idempotency_at_sql_layer(db_session):
    customer = Customer(id="cust-sql", full_name="SQL Test", email="sql@example.com")
    order = Order(
        id="ord-sql",
        order_number="AC-SQL-1",
        customer_id="cust-sql",
        item_name="Keyboard",
        amount=Decimal("2000.00"),
        currency="INR",
        status=OrderStatus.DELIVERED,
        delivered_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db_session.add_all([customer, order])
    db_session.commit()

    # Partial unique index on refund_records(order_id) prevents two active refunds
    db_session.add(
        RefundRecord(
            order_id="ord-sql",
            customer_id="cust-sql",
            amount=Decimal("500.00"),
            currency="INR",
            status=RefundStatus.COMPLETED,
        )
    )
    db_session.commit()

    db_session.add(
        RefundRecord(
            order_id="ord-sql",
            customer_id="cust-sql",
            amount=Decimal("500.00"),
            currency="INR",
            status=RefundStatus.APPROVED,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Unique operation_key on action_executions prevents two succeeded executions on same order
    db_session.add(
        ActionExecution(
            thread_id="t1",
            idempotency_key="k1",
            operation_key="refund:order:ord-sql",
            customer_id="cust-sql",
            action_type="refund",
            target_identifier="AC-SQL-1",
            amount=Decimal("500.00"),
            currency="INR",
            status=ExecutionStatus.SUCCEEDED,
            simulated=True,
            message="first",
        )
    )
    db_session.commit()

    db_session.add(
        ActionExecution(
            thread_id="t2",
            idempotency_key="k2",
            operation_key="refund:order:ord-sql",
            customer_id="cust-sql",
            action_type="refund",
            target_identifier="AC-SQL-1",
            amount=Decimal("500.00"),
            currency="INR",
            status=ExecutionStatus.SUCCEEDED,
            simulated=True,
            message="second",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_concurrent_duplicate_refund_executions_only_succeed_once(tmp_path: Path):
    db_path = tmp_path / "concurrent.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    try:
        with SessionLocal() as seed_db:
            seed_db.add(Customer(id="cust-race", full_name="Race User", email="race@example.com"))
            seed_db.add(
                Order(
                    id="ord-race",
                    order_number="AC-RACE-1",
                    customer_id="cust-race",
                    item_name="Monitor",
                    amount=Decimal("3000.00"),
                    currency="INR",
                    status=OrderStatus.DELIVERED,
                    delivered_at=datetime.now(timezone.utc) - timedelta(days=1),
                )
            )
            seed_db.commit()

        action = ProposedAction(
            action_type=ActionType.REFUND,
            customer_id="cust-race",
            order_number="AC-RACE-1",
            refund_amount=Decimal("1000.00"),
        )
        decision = PolicyDecision(
            outcome=PolicyOutcome.ALLOW,
            action_type=ActionType.REFUND,
            reason_codes=[ReasonCode.AUTO_REFUND_ELIGIBLE],
            explanation="Allowed",
            evaluated_at=datetime.now(timezone.utc),
            requires_human_approval=False,
        )

        barrier = Barrier(2)
        results: list[str] = []

        def worker(thread_label: str) -> None:
            with SessionLocal() as worker_db:
                barrier.wait(timeout=5)
                res = SimulatedExecutionService.execute_actions(
                    worker_db,
                    thread_id=thread_label,
                    actions=[(action, decision)],
                    approval_status="not_required",
                )
                results.append(res.overall_status)

        t1 = Thread(target=worker, args=("race-thread-1",))
        t2 = Thread(target=worker, args=("race-thread-2",))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        assert sorted(results) == ["duplicate_blocked", "succeeded"]
        with SessionLocal() as verify_db:
            assert verify_db.query(RefundRecord).count() == 1
            assert verify_db.query(ActionExecution).count() == 1
    finally:
        engine.dispose()


def test_approval_endpoint_rejects_missing_and_invalid_reviewer_auth(client):
    cust = client.post(
        "/api/v1/customers",
        json={"full_name": "Auth Test", "email": "auth@example.com"},
    ).json()
    client.post(
        "/api/v1/orders",
        json={
            "order_number": "AC-AUTH-1",
            "customer_id": cust["id"],
            "item_name": "Tablet",
            "amount": "4000.00",
            "currency": "INR",
            "status": "delivered",
            "delivered_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
        },
    )

    paused = client.post(
        "/api/v1/agent/requests",
        json={
            "customer_id": cust["id"],
            "message": "Please refund ₹2500 for order AC-AUTH-1.",
            "thread_id": "thread-auth-check",
        },
    )
    assert paused.status_code == 200
    assert paused.json()["status"] == "awaiting_approval"

    # Missing token (even with client-supplied reviewer string) must fail 401
    no_auth = client.post(
        "/api/v1/agent/threads/thread-auth-check/approval",
        json={"approved": True, "reviewer": "ops-lead"},
    )
    assert no_auth.status_code == 401

    # Invalid / forged token must fail 403
    bad_auth = client.post(
        "/api/v1/agent/threads/thread-auth-check/approval",
        headers={"Authorization": "Bearer customer-fake-token"},
        json={"approved": True, "reviewer": "ops-lead"},
    )
    assert bad_auth.status_code == 403

    # Order must still be awaiting approval and NOT refunded
    assert client.get("/api/v1/orders/AC-AUTH-1").json()["status"] == "delivered"
    assert client.get("/api/v1/agent/threads/thread-auth-check").json()["status"] == "awaiting_approval"


def test_agent_requests_cannot_self_elevate_actor_role(client):
    cust_1 = client.post(
        "/api/v1/customers",
        json={"full_name": "User One", "email": "u1@example.com"},
    ).json()
    cust_2 = client.post(
        "/api/v1/customers",
        json={"full_name": "User Two", "email": "u2@example.com"},
    ).json()
    client.post(
        "/api/v1/orders",
        json={
            "order_number": "AC-SPOOF-1",
            "customer_id": cust_2["id"],
            "item_name": "Speaker",
            "amount": "1500.00",
            "currency": "INR",
            "status": "delivered",
            "delivered_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
        },
    )

    resp = client.post(
        "/api/v1/agent/requests",
        json={
            "customer_id": cust_1["id"],
            "message": "Please refund ₹500 for order AC-SPOOF-1.",
            "actor": {"role": "admin", "actor_id": cust_2["id"], "is_authenticated": True},
        },
    )
    assert resp.status_code == 200
    assert resp.json()["policy_decision"]["outcome"] == "REJECT"
    assert "OWNERSHIP_MISMATCH" in resp.json()["policy_decision"]["reason_codes"]
