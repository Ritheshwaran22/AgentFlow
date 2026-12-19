# AgentCore — Milestone 6 Pre-Implementation Codebase Audit

**Audit Date:** 2026-12-18  
**Environment:** Windows, Python `3.10.11`, Node `v24.19.0`  
**Scope:** Backend (`backend/`), Frontend (`frontend/`), Database/Checkpointing, Auth, LangGraph, FastMCP, Tests, and Observability.

---

## 1. Existing Implementation (Milestones 1–5)

- **FastAPI Backend (`backend/app/`)**: Modular routers for `health`, `customers`, `orders`, `subscriptions`, `policy`, and `agent`, with `CORSMiddleware` and `lifespan` management.
- **Database & Models (`app/models/`, `app/db/`)**: SQLAlchemy 2.0 `DeclarativeBase` with `Customer`, `Order`, `Subscription`, `RefundRecord` (partial unique index `uq_refund_records_active_order`), and `ActionExecution` (unique `idempotency_key` and `operation_key`). Schema creation currently relies on `Base.metadata.create_all(bind=engine)`.
- **Deterministic Policy Engine (`app/policy/`)**: Pure Python + Pydantic rule engine (`PolicyEngine`) enforcing customer ownership, 7-day return window, ₹1,500 automatic refund limit, repeated-refund risk (`>= 2` in 30 days), and strict `REJECT > REQUIRE_APPROVAL > ALLOW` precedence.
- **LangGraph Workflow (`app/agent/`)**: 6-node `StateGraph` (`triage`, `fetch_context`, `evaluate_policy`, `human_approval` with `interrupt()` / `Command(resume=...)`, `execute_action`, `respond`) backed by `SqliteSaver` checkpoints.
- **FastMCP Layer (`app/mcp/`)**: `fastmcp==2.14.7` server mounted at `/mcp` (`streamable-http` + `StaticTokenVerifier`), 4 read tools + 2 operational tools, fresh `PolicyEngine` re-evaluation, and HMAC-SHA256 `approval_proof`.
- **Frontend (`frontend/`)**: Next.js `15.5.31` TypeScript + Tailwind UI with Customer Workspace (`/`) and Reviewer Operations Dashboard (`/operations`).
- **Current Verification Baseline**: 61 passing pytest tests, Ruff passing, Next.js lint/typecheck/build passing, and 8 passing Playwright E2E scenarios.

---

## 2. Security Weaknesses Identified

1. **Unauthenticated Customer Endpoints & Cross-Customer Reads**:
   - `GET /api/v1/customers`, `GET /api/v1/customers/{customer_id}`, `GET /api/v1/orders/{order_number}`, `GET /api/v1/orders?customer_id=...`, `GET /api/v1/subscriptions?...`, `POST /api/v1/agent/requests`, `GET /api/v1/agent/threads?customer_id=...`, and `GET /api/v1/agent/threads/{thread_id}` currently accept caller-supplied identifiers without verifying a server-side authenticated customer token.
   - Any caller knowing an `order_number`, `subscription_number`, or `thread_id` can inspect another customer's records.
2. **Development-Only Static Auth & Missing Fail-Closed Production Guard**:
   - `app/core/auth.py` validates static development strings (`DEV_REVIEWER_TOKENS`, `DEV_MCP_TOKEN`) instead of standards-based OIDC/JWT verification (`iss`, `aud`, `exp`, `sub`, roles, JWKS / asymmetric or HMAC key verification).
   - Application startup does not fail closed when `ENVIRONMENT=production` lacks required JWT/OIDC configuration and production signing secrets.
3. **Approval Replay & Context Binding**:
   - While `operation_key` blocks duplicate execution on the same order/subscription at the SQL layer, `approval_proof` is not yet time-bounded/nonce-bound (`jti`/`exp`) and tied to the specific checkpoint/action decision hash.
4. **Adversarial & Injection Test Coverage Gaps**:
   - Existing tests cover basic ownership mismatch, forged proof, and basic NL spoofing, but lack a dedicated 20+ scenario adversarial security suite covering JWT expiry/forgery, customer self-approval, customer-on-customer thread/order snooping, prompt injection against LLM intent extraction, approval replay, and boundary/race conditions.

---

## 3. Database & Migration Limitations

1. **No Schema Migration History**: `Base.metadata.create_all` cannot add columns, indexes, or constraints safely to existing databases without manual intervention. **Alembic** is needed with an initial migration that preserves existing tables/records.
2. **Checkpointer Coupled to SQLite**: `AgentOrchestrationService` instantiates `SqliteSaver` unconditionally. When `DATABASE_URL` points to PostgreSQL, LangGraph checkpoints must use `PostgresSaver` (`langgraph-checkpoint-postgres`) while keeping `SqliteSaver` as an optional local development mode.
3. **Local Infrastructure Constraint**: Neither `docker` nor a local PostgreSQL server (`psql` / service) is installed on this Windows host. PostgreSQL support and Alembic migrations can be fully implemented and validated structurally, while live PostgreSQL execution tests require an external `DATABASE_URL` (to be tested conditionally or flagged as unverified if no PostgreSQL server is reachable).

---

## 4. Missing Evaluations & Observability

1. **No Structured Evaluation Framework**: No reproducible 30+ scenario benchmark measuring intent extraction, policy compliance, tool selection, approval routing, duplicate/unauthorized blocking, recovery, error handling, and final response accuracy with JSON + Markdown reports.
2. **Limited Execution Tracing & Correlation**:
   - No `X-Correlation-ID` propagated across FastAPI requests -> LangGraph state -> MCP tool calls -> structured JSON logs.
   - No captured node transition timeline with durations (`latency_ms`), MCP tool call trace, approval event log, or persisted trace record inspectable in the Reviewer Operations Dashboard.

---

## 5. Migration Risks & Breaking Changes

- **Existing Test & Dev Compatibility**: Enforcing JWT/customer auth on customer endpoints and `/agent/requests` must remain clean for existing Milestone 1–5 tests and local dev. Solution:
  - Support `AUTH_MODE=oidc_jwt` (mandatory when `ENVIRONMENT=production`) and `AUTH_MODE=development` (explicitly dev-only, supporting signed dev JWTs or dev token headers with clear warnings, while still rejecting cross-customer access and customer-as-reviewer escalation!).
- **SQLite Preservation**: Existing `backend/agentcore.db` and `backend/agentcore_checkpoints.sqlite` must never be deleted or overwritten by Alembic initialization.

---

## 6. Recommended Implementation Sequence

1. **Phase 1 (Complete)**: Audit codebase and verify Python 3.10.11 dependency compatibility (`alembic`, `langgraph-checkpoint-postgres`, `psycopg-pool`, `PyJWT[crypto]`).
2. **Phase 2**: Introduce Alembic migrations (`alembic.ini`, `migrations/`) + dual SQLite/PostgreSQL SQLAlchemy and LangGraph checkpointer factory (`PostgresSaver` / `SqliteSaver`) + connection safety checks.
3. **Phase 3**: Implement OIDC/JWT authentication (`iss`, `aud`, `exp`, JWKS / public-key / dev-HMAC verification), customer + reviewer RBAC enforcement across customer/order/subscription/agent/MCP endpoints, fail-closed production startup validation, and nonce/TTL-bound approval proofs.
4. **Phase 4**: Build the dedicated 20+ scenario adversarial security test suite.
5. **Phase 5**: Build the reproducible 30+ scenario agent evaluation framework with JSON & Markdown report generators.
6. **Phase 6**: Add correlation IDs, structured JSON logging (PII/secret-redacted), persisted workflow execution traces, bounded recursion/retry safeguards, and trace inspection APIs.
7. **Phase 7**: Integrate auth state, session expiry, trace inspector, and evaluation visibility cleanly into the existing Next.js frontend without redesigning it.
8. **Phase 8**: Update documentation (`README.md`, `.env.example`, `docs/*.md`) and run complete backend + frontend verification.
