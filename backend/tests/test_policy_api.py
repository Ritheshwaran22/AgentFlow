from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.models.order import Order
from app.models.refund import RefundRecord, RefundStatus
from app.models.subscription import Subscription


def _create_customer(client, *, name: str = "Asha Kumar", email: str = "asha@example.com") -> str:
    resp = client.post(
        "/api/v1/customers",
        json={"full_name": name, "email": email},
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def _create_order(
    client,
    *,
    customer_id: str,
    order_number: str = "AC-5001",
    amount: str = "2500.00",
    status: str = "delivered",
    days_ago: int = 2,
) -> dict:
    delivered_at = (
        (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
        if status == "delivered"
        else None
    )
    resp = client.post(
        "/api/v1/orders",
        json={
            "order_number": order_number,
            "customer_id": customer_id,
            "item_name": "Noise-cancelling Headphones",
            "amount": amount,
            "currency": "INR",
            "status": status,
            "delivered_at": delivered_at,
        },
    )
    assert resp.status_code == 201
    return resp.json()


def _create_subscription(
    client,
    *,
    customer_id: str,
    subscription_number: str = "SUB-5001",
    amount: str = "799.00",
    status: str = "active",
) -> dict:
    resp = client.post(
        "/api/v1/subscriptions",
        json={
            "subscription_number": subscription_number,
            "customer_id": customer_id,
            "plan_name": "AgentCore Plus",
            "amount": amount,
            "currency": "INR",
            "status": status,
        },
    )
    assert resp.status_code == 201
    return resp.json()


def test_api_eligible_refund_below_1500_allowed_and_does_not_mutate_order(client):
    customer_id = _create_customer(client)
    order = _create_order(client, customer_id=customer_id, order_number="AC-5001")

    resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": customer_id},
        json={
            "action_type": "refund",
            "customer_id": customer_id,
            "order_number": order["order_number"],
            "refund_amount": "1200.00",
            "reason": "Damaged box",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["outcome"] == "ALLOW"
    assert body["requires_human_approval"] is False
    assert body["reason_codes"] == ["AUTO_REFUND_ELIGIBLE"]

    # Policy evaluation must never directly execute refunds
    fetched = client.get(f"/api/v1/orders/{order['order_number']}")
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "delivered"


def test_api_refund_exactly_1500_is_allowed(client):
    customer_id = _create_customer(client)
    order = _create_order(client, customer_id=customer_id, order_number="AC-5002")

    resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": customer_id},
        json={
            "action_type": "refund",
            "customer_id": customer_id,
            "order_number": order["order_number"],
            "refund_amount": "1500.00",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["outcome"] == "ALLOW"
    assert resp.json()["reason_codes"] == ["AUTO_REFUND_ELIGIBLE"]


def test_api_refund_above_1500_requires_approval(client):
    customer_id = _create_customer(client)
    order = _create_order(client, customer_id=customer_id, order_number="AC-5003")

    resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": customer_id},
        json={
            "action_type": "refund",
            "customer_id": customer_id,
            "order_number": order["order_number"],
            "refund_amount": "1800.00",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["outcome"] == "REQUIRE_APPROVAL"
    assert body["requires_human_approval"] is True
    assert body["reason_codes"] == ["REFUND_ABOVE_AUTO_LIMIT"]


def test_api_expired_return_window_is_rejected(client):
    customer_id = _create_customer(client)
    order = _create_order(
        client, customer_id=customer_id, order_number="AC-5004", days_ago=10
    )

    resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": customer_id},
        json={
            "action_type": "refund",
            "customer_id": customer_id,
            "order_number": order["order_number"],
            "refund_amount": "900.00",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["outcome"] == "REJECT"
    assert body["reason_codes"] == ["RETURN_WINDOW_EXPIRED"]


def test_api_wrong_customer_ownership_is_rejected(client):
    owner_id = _create_customer(client, name="Owner", email="owner@example.com")
    other_id = _create_customer(client, name="Other", email="other@example.com")
    order = _create_order(client, customer_id=owner_id, order_number="AC-5005")

    # Customer attempting to evaluate another customer's customer_id is blocked at API layer
    cross_customer_resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": other_id},
        json={
            "action_type": "refund",
            "customer_id": owner_id,
            "order_number": order["order_number"],
            "refund_amount": "500.00",
        },
    )
    assert cross_customer_resp.status_code == 403

    # Customer passing own customer_id but another customer's order_number is also blocked
    probing_resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": other_id},
        json={
            "action_type": "refund",
            "customer_id": other_id,
            "order_number": order["order_number"],
            "refund_amount": "500.00",
        },
    )
    assert probing_resp.status_code == 403
    assert "2500" not in probing_resp.text
    assert order["order_number"] not in probing_resp.text

    # Reviewer evaluating mismatched (customer_id, order_number) gets deterministic REJECT with no order metadata leak
    reviewer_resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Reviewer-Token": "dev-reviewer-token"},
        json={
            "action_type": "refund",
            "customer_id": other_id,
            "order_number": order["order_number"],
            "refund_amount": "500.00",
        },
    )
    assert reviewer_resp.status_code == 200
    body = reviewer_resp.json()
    assert body["outcome"] == "REJECT"
    assert body["reason_codes"] == ["OWNERSHIP_MISMATCH"]
    assert "order_id" not in body["metadata"]
    assert "order_number" not in body["metadata"]
    assert "order_amount" not in body["metadata"]
    assert "order_currency" not in body["metadata"]


def test_api_repeated_refund_pattern_from_db_triggers_approval(client, db_session):
    customer_id = _create_customer(client)
    order = _create_order(client, customer_id=customer_id, order_number="AC-5006")
    prior_order_1 = _create_order(
        client, customer_id=customer_id, order_number="AC-5006-P1", days_ago=15
    )
    prior_order_2 = _create_order(
        client, customer_id=customer_id, order_number="AC-5006-P2", days_ago=20
    )

    now = datetime.now(timezone.utc)
    db_session.add_all(
        [
            RefundRecord(
                order_id=prior_order_1["id"],
                customer_id=customer_id,
                amount=Decimal("400.00"),
                currency="INR",
                status=RefundStatus.COMPLETED,
                created_at=now - timedelta(days=5),
            ),
            RefundRecord(
                order_id=prior_order_2["id"],
                customer_id=customer_id,
                amount=Decimal("600.00"),
                currency="INR",
                status=RefundStatus.APPROVED,
                created_at=now - timedelta(days=12),
            ),
        ]
    )
    db_session.commit()

    resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": customer_id},
        json={
            "action_type": "refund",
            "customer_id": customer_id,
            "order_number": order["order_number"],
            "refund_amount": "500.00",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["outcome"] == "REQUIRE_APPROVAL"
    assert body["requires_human_approval"] is True
    assert body["reason_codes"] == ["REPEATED_REFUND_RISK"]


def test_api_missing_order_and_invalid_refund_amount_are_rejected(client):
    customer_id = _create_customer(client)
    order = _create_order(
        client, customer_id=customer_id, order_number="AC-5007", amount="1000.00"
    )

    missing_resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": customer_id},
        json={
            "action_type": "refund",
            "customer_id": customer_id,
            "order_number": "AC-DOES-NOT-EXIST",
            "refund_amount": "500.00",
        },
    )
    assert missing_resp.status_code == 200
    assert missing_resp.json()["outcome"] == "REJECT"
    assert missing_resp.json()["reason_codes"] == ["ORDER_NOT_FOUND"]

    zero_resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": customer_id},
        json={
            "action_type": "refund",
            "customer_id": customer_id,
            "order_number": order["order_number"],
            "refund_amount": "0.00",
        },
    )
    assert zero_resp.status_code == 200
    assert zero_resp.json()["outcome"] == "REJECT"
    assert zero_resp.json()["reason_codes"] == ["INVALID_REFUND_AMOUNT"]

    excess_resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": customer_id},
        json={
            "action_type": "refund",
            "customer_id": customer_id,
            "order_number": order["order_number"],
            "refund_amount": "1200.00",
        },
    )
    assert excess_resp.status_code == 200
    assert excess_resp.json()["outcome"] == "REJECT"
    assert excess_resp.json()["reason_codes"] == ["REFUND_EXCEEDS_ORDER_AMOUNT"]


def test_api_eligible_subscription_cancellation_and_no_side_effects(client, db_session):
    customer_id = _create_customer(client)
    sub = _create_subscription(
        client, customer_id=customer_id, subscription_number="SUB-5001"
    )

    resp = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": customer_id},
        json={
            "action_type": "subscription_cancellation",
            "customer_id": customer_id,
            "subscription_number": sub["subscription_number"],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["outcome"] == "ALLOW"
    assert body["requires_human_approval"] is False
    assert body["reason_codes"] == ["AUTO_CANCELLATION_ELIGIBLE"]

    # Verify policy evaluation did not cancel the subscription in DB
    db_sub = db_session.get(Subscription, sub["id"])
    assert db_sub is not None
    assert db_sub.status.value == "active"

    # Also verify order table was not mutated
    assert db_session.query(Order).count() == 0


def test_api_unauthorized_subscription_cancellation_is_rejected(client):
    customer_id = _create_customer(client)
    other_id = _create_customer(client, name="Other Sub", email="other_sub@example.com")
    sub = _create_subscription(
        client, customer_id=customer_id, subscription_number="SUB-5002"
    )

    # 1. Unauthenticated requests must be rejected with 401 regardless of body actor
    unauthenticated = client.post(
        "/api/v1/policy/evaluate",
        json={
            "action_type": "subscription_cancellation",
            "customer_id": customer_id,
            "subscription_number": sub["subscription_number"],
            "actor": {"role": "admin", "actor_id": "forged", "is_authenticated": True},
        },
    )
    assert unauthenticated.status_code == 401

    # 2. Cross-customer subscription cancellation probe must be rejected with 403
    cross_customer = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": other_id},
        json={
            "action_type": "subscription_cancellation",
            "customer_id": other_id,
            "subscription_number": sub["subscription_number"],
        },
    )
    assert cross_customer.status_code == 403
    assert sub["subscription_number"] not in cross_customer.text

    # 3. Untrusted client-supplied actor is ignored and replaced with server principal
    impersonated_actor = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Customer-Id": customer_id},
        json={
            "action_type": "subscription_cancellation",
            "customer_id": customer_id,
            "subscription_number": sub["subscription_number"],
            "actor": {
                "role": "anonymous",
                "actor_id": "different-customer-id",
                "is_authenticated": False,
            },
        },
    )
    assert impersonated_actor.status_code == 200
    assert impersonated_actor.json()["outcome"] == "ALLOW"
    assert impersonated_actor.json()["reason_codes"] == ["AUTO_CANCELLATION_ELIGIBLE"]

    # 4. Authenticated reviewer can evaluate any customer's subscription
    reviewer_eval = client.post(
        "/api/v1/policy/evaluate",
        headers={"X-Reviewer-Token": "dev-reviewer-token"},
        json={
            "action_type": "subscription_cancellation",
            "customer_id": customer_id,
            "subscription_number": sub["subscription_number"],
        },
    )
    assert reviewer_eval.status_code == 200
    assert reviewer_eval.json()["outcome"] == "ALLOW"
