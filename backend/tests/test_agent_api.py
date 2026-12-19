from datetime import datetime, timedelta, timezone


def _create_customer(client, *, name: str = "Asha Kumar", email: str = "asha@example.com") -> str:
    resp = client.post(
        "/api/v1/customers",
        json={"full_name": name, "email": email},
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def _create_delivered_order(
    client, *, customer_id: str, order_number: str, amount: str = "2500.00", days_ago: int = 2
) -> dict:
    resp = client.post(
        "/api/v1/orders",
        json={
            "order_number": order_number,
            "customer_id": customer_id,
            "item_name": "Wireless Headphones",
            "amount": amount,
            "currency": "INR",
            "status": "delivered",
            "delivered_at": (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat(),
        },
    )
    assert resp.status_code == 201
    return resp.json()


def test_agent_api_auto_refund_flow(client):
    customer_id = _create_customer(client)
    _create_delivered_order(client, customer_id=customer_id, order_number="AC-7001")

    resp = client.post(
        "/api/v1/agent/requests",
        json={
            "customer_id": customer_id,
            "message": "Please refund ₹1200 for order AC-7001.",
            "thread_id": "api-thread-1",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert body["policy_decision"]["outcome"] == "ALLOW"
    assert body["execution_result"]["overall_status"] == "succeeded"

    order = client.get("/api/v1/orders/AC-7001").json()
    assert order["status"] == "refunded"


def test_agent_api_approval_interrupt_and_resume_flow(client):
    customer_id = _create_customer(client)
    _create_delivered_order(
        client, customer_id=customer_id, order_number="AC-7002", amount="3200.00"
    )

    paused = client.post(
        "/api/v1/agent/requests",
        json={
            "customer_id": customer_id,
            "message": "Please refund ₹2400 for order AC-7002.",
            "thread_id": "api-thread-2",
        },
    )
    assert paused.status_code == 200
    assert paused.json()["status"] == "awaiting_approval"
    assert paused.json()["approval_status"] == "pending"

    status_resp = client.get("/api/v1/agent/threads/api-thread-2")
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "awaiting_approval"

    resumed = client.post(
        "/api/v1/agent/threads/api-thread-2/approval",
        headers={"X-Reviewer-Token": "dev-reviewer-token"},
        json={"approved": True, "reviewer": "spoofed-body-name", "notes": "Approved via API"},
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "completed"
    assert resumed.json()["approval_status"] == "approved"
    assert resumed.json()["approval_reviewer"] == "ops-lead"
    assert resumed.json()["execution_result"]["overall_status"] == "succeeded"

    # Resuming a completed thread returns 409 Conflict
    second_resume = client.post(
        "/api/v1/agent/threads/api-thread-2/approval",
        headers={"X-Reviewer-Token": "dev-reviewer-token"},
        json={"approved": True},
    )
    assert second_resume.status_code == 409


def test_agent_api_missing_thread_returns_404(client):
    assert client.get("/api/v1/agent/threads/does-not-exist").status_code == 404
    assert (
        client.post(
            "/api/v1/agent/threads/does-not-exist/approval",
            headers={"X-Reviewer-Token": "dev-reviewer-token"},
            json={"approved": True},
        ).status_code
        == 404
    )


def test_agent_api_operations_queue_and_audit_endpoints_require_reviewer_auth(client):
    customer_id = _create_customer(client)
    _create_delivered_order(
        client, customer_id=customer_id, order_number="AC-7003", amount="3500.00"
    )
    client.post(
        "/api/v1/agent/requests",
        json={
            "customer_id": customer_id,
            "message": "Please refund ₹1200 for order AC-7003.",
            "thread_id": "api-thread-audit",
        },
    )

    assert client.get("/api/v1/agent/reviewer/me").status_code == 401
    assert client.get("/api/v1/agent/threads").status_code == 401
    assert client.get("/api/v1/agent/executions").status_code == 401

    # Customer-filtered thread listing works for customer workspace
    cust_threads = client.get(f"/api/v1/agent/threads?customer_id={customer_id}")
    assert cust_threads.status_code == 200
    assert len(cust_threads.json()) == 1

    headers = {"X-Reviewer-Token": "dev-reviewer-token"}
    me = client.get("/api/v1/agent/reviewer/me", headers=headers)
    assert me.status_code == 200
    assert me.json() == {"reviewer_id": "ops-lead", "role": "reviewer"}

    all_threads = client.get("/api/v1/agent/threads", headers=headers)
    assert all_threads.status_code == 200
    assert len(all_threads.json()) == 1

    executions = client.get("/api/v1/agent/executions", headers=headers)
    assert executions.status_code == 200
    assert len(executions.json()) == 1
    assert executions.json()[0]["target_identifier"] == "AC-7003"
