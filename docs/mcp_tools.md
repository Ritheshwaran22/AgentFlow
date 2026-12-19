# AgentCore MCP Tool Layer (Milestone 4)

AgentCore integrates **FastMCP** (`2.14.7`) as a controlled tool boundary between the LangGraph agent workflow and the backend services/database.

## Architecture

```mermaid
flowchart LR
    Customer["Customer / Caller"] --> FastAPI["FastAPI API (/api/v1/agent/*)"]
    FastAPI --> LangGraph["LangGraph Workflow"]
    LangGraph --> PolicyEngine["Deterministic PolicyEngine"]
    PolicyEngine -->|ALLOW| MCPTools["MCP Tools (FastMCP)"]
    PolicyEngine -->|REQUIRE_APPROVAL| HumanApproval["Human Approval (Authorized Reviewer + interrupt)"]
    HumanApproval -->|Approved + Signed Proof| MCPTools
    LangGraph -->|Read Context| MCPTools
    MCPTools --> Services["Services (PolicyService / SimulatedExecutionService)"]
    Services --> Database[("SQLite / PostgreSQL + Unique Constraints")]
```

## Available MCP Tools

Defined in [tools.py](file:///E:/Downloads/AgentCore-Milestone-1/backend/app/mcp/tools.py) with strict Pydantic `extra="forbid"` schemas in [schemas.py](file:///E:/Downloads/AgentCore-Milestone-1/backend/app/mcp/schemas.py):

### Read Tools
1. **`get_customer_orders(customer_id)`**
   - Returns `{customer_exists, orders, error}` containing non-sensitive `OrderSummary` items owned by `customer_id`.
2. **`get_order_details(customer_id, order_number)`**
   - Returns `{found, ownership_mismatch, order, error}`. Never returns order details belonging to another customer.
3. **`get_subscription_details(customer_id, subscription_number)`**
   - Returns `{found, ownership_mismatch, subscription, error}`. Enforces `subscription.customer_id == customer_id`.
4. **`get_refund_history(customer_id, lookback_days=30)`**
   - Returns `{customer_exists, refunds, recent_refund_count, error}` for `approved`/`completed` refunds within `lookback_days`.

### Operational Tools
5. **`execute_refund(thread_id, customer_id, order_number, refund_amount, policy_decision, ...)`**
   - Re-evaluates `PolicyEngine` fresh against the live database immediately before execution.
   - Executes a simulated refund via `SimulatedExecutionService` only if `ALLOW`, or `REQUIRE_APPROVAL` with `approval_status == "approved"` and a valid HMAC-SHA256 `approval_proof`.
   - Enforces database-level idempotency (`ActionExecution.operation_key` and `RefundRecord` partial unique index).
6. **`cancel_subscription(thread_id, customer_id, subscription_number, policy_decision, ...)`**
   - Re-evaluates `PolicyEngine` fresh against the live database immediately before execution.
   - Executes a simulated cancellation via `SimulatedExecutionService` with `operation_key` idempotency protection.

## Tool Authorization & Security Boundaries

- **Transport / Caller Authentication**:
  - Streamable HTTP (`/mcp`) enforces `StaticTokenVerifier` requiring `Authorization: Bearer <MCP_AUTH_TOKEN>` (or `DEV_MCP_TOKEN` strictly in `ENVIRONMENT=development` & `AUTH_MODE=development`) with `scope: mcp:read`.
  - Every tool additionally runs `authorize_mcp_tool_call(ctx)` so both HTTP and in-process MCP calls reject unauthenticated callers (`ToolError`).
- **PolicyEngine Cannot Be Bypassed (Server Clock Authoritative)**:
  - Operational tools ignore forged `ALLOW` claims and **ignore caller-provided `evaluated_at` timestamps**, re-running `evaluate_proposed_action` against live DB state and authoritative server UTC time immediately before writing.
- **Reviewer Authorization & Approval Proof**:
  - `POST /api/v1/agent/threads/{thread_id}/approval` requires an authenticated reviewer (OIDC Bearer JWT, HttpOnly reviewer cookie + `X-CSRF-Token`, or dev `X-Reviewer-Token`).
  - Client-supplied `reviewer` body strings are ignored; reviewer identity comes strictly from the verified token.
  - When approved, `AgentOrchestrationService` signs a server-side HMAC-SHA256 `approval_proof` bound to `(thread_id, customer_id, reviewer_id)`. `execute_refund` and `cancel_subscription` reject missing, expired, replayed (`used_approval_tokens`), or tampered proofs.
- **No Untrusted NL Customer IDs**:
  - Read and operational tools operate only on the authenticated `customer_id` passed by the server workflow.
- **No Sensitive Data Leakage or Real Payments**:
  - Customer email/PII and credentials are never returned by MCP tools or logged; all refunds and cancellations are simulated in-database (`simulated=True`).

## Transport & Startup Instructions (Windows / Python 3.10)

### Option A: Integrated Mode (Default)
FastAPI mounts the authenticated FastMCP Streamable HTTP app at `/mcp` and `AgentOrchestrationService` maintains a single persistent `MCPToolClient` session for the application lifecycle:

```powershell
cd E:\Downloads\AgentCore-Milestone-1\backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

### Option B: Standalone MCP Server Mode
Start the MCP server separately on `http://127.0.0.1:8001/mcp`:

```powershell
cd E:\Downloads\AgentCore-Milestone-1\backend
.\.venv\Scripts\Activate.ps1
python -m app.mcp.server
```

Then set `MCP_SERVER_URL=http://127.0.0.1:8001/mcp` in `backend/.env` before starting FastAPI so `MCPToolClient` connects over Streamable HTTP.

## Example Tool Calls

### Read Tool (`get_order_details`)
```json
{
  "tool": "get_order_details",
  "arguments": {
    "customer_id": "2c8b0f74-8b1b-4d7e-9c0c-6b0d1f8c4a12",
    "order_number": "AC-5001"
  }
}
```
Response:
```json
{
  "found": true,
  "ownership_mismatch": false,
  "order": {
    "id": "a7f2...",
    "order_number": "AC-5001",
    "customer_id": "2c8b0f74-8b1b-4d7e-9c0c-6b0d1f8c4a12",
    "item_name": "Wireless Headphones",
    "amount": "2500.00",
    "currency": "INR",
    "status": "delivered"
  },
  "error": null
}
```

### Operational Tool (`execute_refund`)
```json
{
  "tool": "execute_refund",
  "arguments": {
    "thread_id": "thread-123",
    "customer_id": "2c8b0f74-8b1b-4d7e-9c0c-6b0d1f8c4a12",
    "order_number": "AC-5001",
    "refund_amount": "1200.00",
    "policy_decision": {
      "outcome": "ALLOW",
      "action_type": "refund",
      "reason_codes": ["AUTO_REFUND_ELIGIBLE"],
      "explanation": "Eligible",
      "evaluated_at": "2026-12-18T08:00:00Z",
      "requires_human_approval": false
    }
  }
}
```
Response:
```json
{
  "action_type": "refund",
  "target_identifier": "AC-5001",
  "status": "succeeded",
  "simulated": true,
  "idempotency_key": "refund:thread-123:AC-5001",
  "execution_id": "...",
  "refund_record_id": "...",
  "message": "Simulated refund of ₹1200.00 completed for order 'AC-5001'."
}
```

## Development vs Production Authentication Boundaries

- In **`development` mode** (`ENVIRONMENT=development`, `AUTH_MODE=development`), local testing can use `DEV_REVIEWER_TOKENS`, `X-Customer-Id`, and `DEV_MCP_TOKEN` alongside local signing secrets.
- In **`oidc_jwt` / `production` mode** (`AUTH_MODE=oidc_jwt` or `ENVIRONMENT=production`), all API endpoints (`/customers`, `/orders`, `/subscriptions`, `/policy/evaluate`, `/agent/*`) require server-verified OIDC/JWT tokens or signed HttpOnly session cookies, development fallback credentials are completely disabled, and `validate_security_configuration()` refuses startup unless non-default secrets (`MCP_AUTH_TOKEN`, `APPROVAL_SIGNING_SECRET`, `SESSION_SIGNING_SECRET`) and valid OIDC config are provided.
- **Do not deploy development tokens or secrets to production.**
