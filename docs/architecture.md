# AgentCore System Architecture

AgentCore separates untrusted natural-language parsing from deterministic policy enforcement, authenticated identity checks, human authorization, and idempotent database execution.

```mermaid
flowchart LR
    U[Next.js Frontend\nCustomer & Reviewer UI] -->|OIDC JWT / Session + X-Correlation-ID| API[FastAPI Backend\nAuth + RBAC + Middleware]
    API -->|Submit / Resume + Trace| LG[LangGraph Workflow\nrecursion_limit=20]
    LG --> T[triage\nStrict Pydantic Validation]
    T --> FC[fetch_context\nMCP Read Tools]
    FC --> PE[evaluate_policy\nDeterministic PolicyEngine]
    PE -->|ALLOW| EX[execute_action\nMCP Operational Tools]
    PE -->|REQUIRE_APPROVAL| HA[human_approval\ninterrupt / Command resume]
    HA -->|Reviewer Approved + Signed Single-Use JTI Proof| EX
    HA -->|Reviewer Rejected| RS[respond]
    PE -->|REJECT| RS
    EX --> DB[(SQLite or PostgreSQL\nApp Data + Checkpoints + WorkflowTrace)]
    EX --> RS
```

## Key Layers

1. **Identity & API Boundary (`app/core/auth.py`, `app/main.py`)**
   - Correlation IDs (`X-Correlation-ID`) bound via `ContextVar` and echoed in responses and structured JSON logs (with automatic token/secret/email redaction).
   - OIDC/JWT validation in `oidc_jwt` / `production` mode; isolated `development` header/token support with fail-closed startup checks.
   - Server-side ownership checks prevent cross-customer access and customer self-approval.

2. **LangGraph Orchestration (`app/agent/`)**
   - Six typed state nodes (`triage` → `fetch_context` → `evaluate_policy` → `human_approval` → `execute_action` → `respond`).
   - `human_approval` holds zero side effects because LangGraph re-enters interrupted nodes on `Command(resume=...)`.
   - Durable state persisted via `SqliteSaver` (dev) or `PostgresSaver` (PostgreSQL).

3. **Deterministic Policy Authority (`app/policy/`)**
   - Evaluates refund amount caps (₹1,500 automatic limit), 7-day return window, customer ownership, order/subscription status, and refund velocity without using any LLM.
   - LLM intent output (`extra="forbid"`) cannot supply `customer_id`, `policy_decision`, or authorization flags.

4. **Controlled MCP Tool Layer (`app/mcp/`)**
   - Four read tools (`get_customer_orders`, `get_order_details`, `get_subscription_details`, `get_refund_history`).
   - Two protected operational tools (`execute_refund`, `cancel_subscription`) requiring MCP bearer token authentication, fresh policy re-evaluation, and signed single-use (`jti`) approval proofs for `REQUIRE_APPROVAL` operations.

5. **Observability & Evaluation (`app/core/logging.py`, `app/services/trace_service.py`, `app/evaluation/`)**
   - `WorkflowTrace` persists node transitions, latency, MCP tool calls, approval events, failures, and optional LLM token usage per thread.
   - Offline reproducible evaluation suite (`app/evaluation/`) exercises 34 deterministic scenarios (+ optional live-LLM scenarios) and exports JSON/Markdown reports inspectable in the reviewer dashboard.
