import json
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

from app.agent.intent import ConfiguredLLMClient, extract_intent_with_usage
from app.core.config import Settings
from app.core.logging import JsonLogFormatter, redact_sensitive_data
from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.services.agent_service import AgentOrchestrationService


def test_json_log_formatter_redacts_secrets_and_emails():
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="agentcore.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="Caller alice.secret@example.com used Bearer super-secret-jwt-token and api_key=sk-12345",
        args=(),
        exc_info=None,
    )
    record.correlation_id = "corr-test-1"
    record.headers = {
        "Authorization": "Bearer abc.def.ghi",
        "X-Reviewer-Token": "dev-reviewer-secret",
        "approval_proof": "hmac.proof",
        "safe_field": "ok",
    }

    parsed = json.loads(formatter.format(record))
    assert parsed["correlation_id"] == "corr-test-1"
    assert "super-secret-jwt-token" not in parsed["message"]
    assert "sk-12345" not in parsed["message"]
    assert "alice.secret@example.com" not in parsed["message"]
    assert "a***@example.com" in parsed["message"]
    assert parsed["fields"]["headers"]["Authorization"] == "[REDACTED]"
    assert parsed["fields"]["headers"]["X-Reviewer-Token"] == "[REDACTED]"
    assert parsed["fields"]["headers"]["approval_proof"] == "[REDACTED]"
    assert parsed["fields"]["headers"]["safe_field"] == "ok"

    assert redact_sensitive_data({"nested": {"password": "pw"}})["nested"]["password"] == "[REDACTED]"


def test_llm_bounded_retry_and_token_usage_capture(monkeypatch):
    calls = {"count": 0}

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict[str, Any]):
            self.status_code = status_code
            self._payload = payload

        def raise_for_status(self):
            if self.status_code >= 400:
                request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
                response = httpx.Response(self.status_code, request=request)
                raise httpx.HTTPStatusError("server error", request=request, response=response)

        def json(self):
            return self._payload

    def fake_post(url, headers, json, timeout):
        calls["count"] += 1
        if calls["count"] == 1:
            return FakeResponse(503, {})
        return FakeResponse(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "content": '{"intent_type": "refund", "order_number": "AC-1001", "refund_amount": "500"}'
                        }
                    }
                ],
                "usage": {
                    "prompt_tokens": 110,
                    "completion_tokens": 25,
                    "total_tokens": 135,
                },
            },
        )

    monkeypatch.setattr("app.agent.intent.httpx.post", fake_post)
    monkeypatch.setattr("app.agent.intent.time.sleep", lambda _s: None)

    client = ConfiguredLLMClient(
        Settings(llm_provider="openai", llm_api_key="test-key", llm_model="gpt-4o-mini"),
        max_retries=1,
    )
    intent, source, err, usage = extract_intent_with_usage(
        "Refund 500 for AC-1001", llm_client=client
    )
    assert calls["count"] == 2
    assert err is None
    assert source == "llm"
    assert intent is not None and intent.order_number == "AC-1001"
    assert usage == {"prompt_tokens": 110, "completion_tokens": 25, "total_tokens": 135}


def test_llm_exhausted_retries_fail_safely(monkeypatch):
    def always_timeout(url, headers, json, timeout):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr("app.agent.intent.httpx.post", always_timeout)
    monkeypatch.setattr("app.agent.intent.time.sleep", lambda _s: None)

    client = ConfiguredLLMClient(
        Settings(llm_provider="openai", llm_api_key="test-key"),
        max_retries=1,
    )
    intent, source, err, usage = extract_intent_with_usage(
        "Refund 500 for AC-1001", llm_client=client
    )
    assert intent is None
    assert source == "validation_failed"
    assert err is not None
    assert usage is None


def test_workflow_trace_persistence_correlation_id_and_reviewer_rbac(
    client, db_session_factory
):
    now = datetime.now(timezone.utc)
    with db_session_factory() as db:
        cust = Customer(email="trace.user@example.com", full_name="Trace User")
        db.add(cust)
        db.flush()
        order = Order(
            order_number="AC-TRACE-1",
            customer_id=cust.id,
            item_name="Monitor",
            amount=Decimal("3200.00"),
            currency="INR",
            status=OrderStatus.DELIVERED,
            delivered_at=now - timedelta(days=1),
        )
        db.add(order)
        db.commit()
        cust_id = cust.id

    res = client.post(
        "/api/v1/agent/requests",
        headers={
            "X-Customer-Id": cust_id,
            "X-Correlation-ID": "corr-e2e-trace-1",
        },
        json={
            "customer_id": cust_id,
            "message": "Please refund ₹3200 for order AC-TRACE-1",
        },
    )
    assert res.status_code == 200
    assert res.headers.get("X-Correlation-ID") == "corr-e2e-trace-1"
    thread_id = res.json()["thread_id"]
    assert res.json()["status"] == "awaiting_approval"
    assert res.json()["correlation_id"] == "corr-e2e-trace-1"

    # Customer cannot view reviewer traces or evaluations
    assert (
        client.get(
            f"/api/v1/agent/traces/{thread_id}",
            headers={"X-Customer-Id": cust_id},
        ).status_code
        in (401, 403)
    )
    assert (
        client.get(
            "/api/v1/agent/evaluations/latest",
            headers={"X-Customer-Id": cust_id},
        ).status_code
        in (401, 403)
    )

    reviewer_headers = {"X-Reviewer-Token": "dev-reviewer-token"}
    paused_trace = client.get(
        f"/api/v1/agent/traces/{thread_id}", headers=reviewer_headers
    )
    assert paused_trace.status_code == 200
    t_body = paused_trace.json()
    assert t_body["correlation_id"] == "corr-e2e-trace-1"
    assert t_body["policy_outcome"] == "REQUIRE_APPROVAL"
    assert t_body["attempt_count"] == 1
    assert [n["node"] for n in t_body["node_transitions"]] == [
        "triage",
        "fetch_context",
        "evaluate_policy",
    ]
    assert len(t_body["mcp_tool_calls"]) >= 2

    resumed = client.post(
        f"/api/v1/agent/threads/{thread_id}/approval",
        headers={**reviewer_headers, "X-Correlation-ID": "corr-e2e-trace-2"},
        json={"approved": True, "notes": "Approved for trace test"},
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "completed"

    final_trace = client.get(
        f"/api/v1/agent/traces/{thread_id}", headers=reviewer_headers
    ).json()
    assert final_trace["correlation_id"] == "corr-e2e-trace-2"
    assert final_trace["attempt_count"] == 2
    assert final_trace["execution_status"] == "succeeded"
    assert [n["node"] for n in final_trace["node_transitions"]] == [
        "triage",
        "fetch_context",
        "evaluate_policy",
        "human_approval",
        "execute_action",
        "respond",
    ]
    assert any(c["tool"] == "execute_refund" for c in final_trace["mcp_tool_calls"])
    assert any(e["event"] == "approval_approved" for e in final_trace["approval_events"])

    eval_res = client.get("/api/v1/agent/evaluations/latest", headers=reviewer_headers)
    assert eval_res.status_code == 200
    assert "available" in eval_res.json()


def test_recursion_limit_and_mcp_connection_failure_handling(
    db_session_factory, tmp_path: Path
):
    with db_session_factory() as db:
        cust = Customer(email="mcpfail@example.com", full_name="MCP Fail")
        db.add(cust)
        db.commit()
        cust_id = cust.id

    class BrokenMCP:
        def call_tool(self, name: str, arguments: dict[str, Any] | None = None):
            raise RuntimeError("Simulated MCP connection drop")

        def close(self) -> None:
            return None

    svc = AgentOrchestrationService(
        session_factory=db_session_factory,
        checkpoint_db_path=str(tmp_path / "mcpfail.sqlite"),
        mcp_client=BrokenMCP(),  # type: ignore[arg-type]
    )
    try:
        res = svc.submit_request(
            customer_id=cust_id,
            message="Please refund ₹500 for order AC-999",
        )
        assert res.status == "completed"
        assert res.execution_result is None
        assert "No operation was executed" in (res.final_response or "")
    finally:
        svc.close()
