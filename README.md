# AgentCore

**Policy-Enforced Customer Operations Platform**

AgentCore is a stateful customer-operations system that pairs structured LangGraph orchestration and FastMCP tool execution with a deterministic Python policy engine, human-in-the-loop approval checkpoints, idempotent simulated execution, persisted execution traces, and a Next.js workspace and operations dashboard.

Refunds and subscription cancellations are simulated in-database; no real payment gateway is connected.

## Capabilities & Architecture

- [x] FastAPI application and OpenAPI docs (`/docs`) with strict CORS & HTTP security headers
- [x] SQLAlchemy models (`customers`, `orders`, `subscriptions`, `refund_records`, `action_executions`, `used_approval_tokens`, `workflow_traces`, `revoked_sessions`)
- [x] Alembic database migrations (`migrations/` `0001`–`0003`) with safe pre-Alembic SQLite upgrade path
- [x] PostgreSQL 18 primary database & `PostgresSaver` checkpoints (with optional SQLite fallback)
- [x] Deterministic `PolicyEngine` (₹1,500 auto-refund cap, 7-day return window, customer ownership, repeated-refund risk review, authoritative server-clock re-evaluation at execution)
- [x] LangGraph stateful orchestration with durable `interrupt()` / `Command(resume=...)`, concurrency-safe per-thread locks + PostgreSQL advisory locks, `recursion_limit=20`, and O(1) indexed thread listing pagination
- [x] FastMCP tool layer (`get_*` read tools + `execute_refund`, `cancel_subscription` with cryptographic single-use `jti` approval proofs)
- [x] OIDC/JWT & signed HttpOnly cookie + CSRF authentication with server-side session revocation (`revoked_sessions`) and fail-closed production startup validation
- [x] Adversarial security, concurrency, and regression test suites (including live PostgreSQL `agentcore_test` concurrency tests)
- [x] 34-scenario deterministic evaluation suite (+ 2 optional live-LLM scenarios) generating JSON & Markdown reports
- [x] Structured JSON logging with secret/PII redaction, `X-Correlation-ID` propagation, and reviewer-inspectable execution traces
- [x] Rate limiting (`SlidingWindowRateLimiter` on `/api/v1/*` with `429` + `Retry-After`) & isolated public portfolio demo sandboxes (`PUBLIC_DEMO_MODE=true`, `POST /api/v1/auth/demo/session`)
- [x] Next.js App Router frontend with public landing page (`/`), isolated Customer Workspace (`/workspace`), Operations Dashboard (`/operations`), and unauthenticated legal/informational pages (`/about`, `/demo-disclaimer`, `/privacy`, `/terms`, `/cookies`, `/contact`)

## Requirements

- Python 3.10.11 (`3.10+`)
- Node.js 20+ / npm 10+ (for the Next.js frontend)
- PostgreSQL 15+ (verified on local PostgreSQL 18.7) — or optional SQLite fallback with no Docker required

## Quick Setup & Demo Data

### 1. Backend Setup (`backend/`)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

For PostgreSQL 18 (recommended; configure credentials via `%APPDATA%\postgresql\pgpass.conf` rather than committing passwords):

```powershell
# In backend/.env:
# DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5432/agentcore
# CHECKPOINT_BACKEND=postgres
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.db.seed_demo   # Refuses to run if ENVIRONMENT=production
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

Interactive API docs: `http://127.0.0.1:8000/docs`.

### 2. Frontend Setup (`frontend/`)

```powershell
Copy-Item .env.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000` for the public landing page, `http://localhost:3000/workspace` for Customer Workspace, and `http://localhost:3000/operations` for Operations Dashboard. Next.js proxies `/health` and `/api/:path*` same-origin to `BACKEND_INTERNAL_URL` / `NEXT_PUBLIC_API_BASE_URL` so `HttpOnly` + `SameSite=Lax` cookies work cleanly on both `localhost` and `127.0.0.1`.

## 5-Minute Reviewer Walkthrough

1. **Seed sample data (local dev mode)**: Run `python -m app.db.seed_demo` in `backend/` to create demo customer `Asha Kumar (Demo)` with `AC-DEMO-1001` (₹1,200, day 2), `AC-DEMO-1002` (₹2,500, day 2), `AC-DEMO-1003` (₹900, day 12), and `SUB-DEMO-1001` (or enable `PUBLIC_DEMO_MODE=true` so every visitor automatically receives an isolated per-browser sandbox).
2. **Submit automatic & approval requests (`http://localhost:3000/workspace`)**:
   - Select `Asha Kumar (Demo)`, request `"Refund ₹1200 for order AC-DEMO-1001"` -> completes automatically (`ALLOW`, `Refunded`).
   - Request `"Refund ₹2500 for order AC-DEMO-1002"` -> pauses in `Awaiting Approval` with timeline showing `human_approval` interrupt and zero payment mutations.
   - Request `"Refund ₹900 for order AC-DEMO-1003"` -> deterministically blocked (`REJECT`, `RETURN_WINDOW_EXPIRED`).
3. **Review and approve (`http://localhost:3000/operations`)**:
   - Sign in with your configured backend reviewer credential (`dev-reviewer-token` locally; custom strong secrets or OIDC JWT in hosted deployments—never exposed in client source).
   - Inspect the paused `AC-DEMO-1002` thread, its policy explanation, and workflow trace, then click **Approve & Execute** (or **Reject Request**).
   - Observe the single `RefundRecord`, `ActionExecution` (`operation_key`), and updated `WorkflowTrace` in Audit & Trace Inspector.

## Authentication, Public Demo Mode & Deployment Topology

- **Local development (`ENVIRONMENT=development`, `AUTH_MODE=development`, `PUBLIC_DEMO_MODE=false`)**: supports local `X-Customer-Id`, sample customer switching, `DEV_REVIEWER_TOKENS`, and `DEV_MCP_TOKEN`.
- **Public portfolio demo (`PUBLIC_DEMO_MODE=true`)**: fails startup if any default dev secret or default `dev-reviewer-token` / `dev-admin-token` remains set, disables arbitrary cross-customer listing/impersonation, and scopes visitors to per-session `POST /api/v1/auth/demo/session` `HttpOnly` sandboxes while `/operations` remains strictly protected.
- **Production / OIDC mode (`ENVIRONMENT=production`, `AUTH_MODE=oidc_jwt`)**: enforces OIDC/JWT validation (`OIDC_ISSUER`, `OIDC_AUDIENCE`, and `OIDC_DISCOVERY_URL` / `OIDC_JWKS_URL` / `OIDC_PUBLIC_KEY_PEM` / `OIDC_JWT_SECRET`, plus optional `OIDC_CA_BUNDLE`) across all protected endpoints including `/api/v1/policy/evaluate`, requires unique non-default secrets (`MCP_AUTH_TOKEN`, `APPROVAL_SIGNING_SECRET`, `SESSION_SIGNING_SECRET`), enforces `ProxyHeadersMiddleware` (`TRUSTED_PROXY_HOSTS`), forbids wildcard `*` CORS origins and `'none'` JWT algorithms, enables HSTS + `Secure` HttpOnly cookies, and **fails startup** if any requirement is missing.
- **HTTPS & cookie topology**: Deploy Next.js and FastAPI under the **same site / reverse proxy** (or via Next.js server rewrites using `BACKEND_INTERNAL_URL`) over HTTPS with `COOKIE_SECURE=true`, `COOKIE_SAMESITE=lax`, and explicit `CORS_ORIGINS`. See [docs/deployment.md](docs/deployment.md), [docs/security.md](docs/security.md), and [docs/database.md](docs/database.md).

## Public Legal & Informational Routes

Linked in the shared footer and accessible without authentication:

- `/about` — Engineering purpose, capabilities, and demonstration scope
- `/demo-disclaimer` — Clear simulated-operations and synthetic-data disclosure
- `/privacy` — Data collection, storage, cookie, retention, and privacy disclosures
- `/terms` — Permitted demo use, restrictions, and liability terms
- `/cookies` — Exact cookie and browser storage inventory (no analytics/ad cookies)
- `/contact` — Verified repository link and environment-configured maintainer contact (`NEXT_PUBLIC_CONTACT_EMAIL`)

## Verification & Evaluation Commands

Backend (`backend/`):

```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\pytest.exe --ignore=tests/test_postgresql_integration.py -v

# Live PostgreSQL integration & concurrency suite (targets separate test DB):
$env:AGENTCORE_TEST_POSTGRES_URL="postgresql+psycopg://postgres@127.0.0.1:5432/agentcore_test"
.\.venv\Scripts\pytest.exe tests/test_postgresql_integration.py -v

# Deterministic evaluation benchmark:
.\.venv\Scripts\python.exe -m app.evaluation.runner
```

Frontend (`frontend/`):

```powershell
npm run lint
npm run typecheck
npm run build
```

## Remaining Unverified External Integrations

- Real payment gateway / SaaS billing webhooks (all execution is intentionally simulated in-database).
- Live external OIDC Identity Provider (Auth0 / Keycloak / Entra ID) login against hosted infrastructure (full OIDC discovery, `kid` rotation, cookies, and revocation were verified locally against a standards-compliant HTTPS mock IdP).
- Live hosted LLM providers (`LLM_PROVIDER=openai|gemini`) beyond deterministic fallback and local mock HTTP protocol/retry validation.
- Public internet DNS/TLS/cloud hosting, scheduled offsite cloud PostgreSQL backups, and cross-origin cookie deployment (`SameSite=None`).

## Key Documentation

- [docs/architecture.md](docs/architecture.md)
- [docs/deployment.md](docs/deployment.md)
- [docs/security.md](docs/security.md)
- [docs/database.md](docs/database.md)
- [docs/evaluation.md](docs/evaluation.md)
- [docs/policy_engine.md](docs/policy_engine.md)
- [docs/langgraph_workflow.md](docs/langgraph_workflow.md)
- [docs/mcp_tools.md](docs/mcp_tools.md)
- [docs/milestone_6_audit.md](docs/milestone_6_audit.md)
- [docs/milestone_6_1_audit.md](docs/milestone_6_1_audit.md)
