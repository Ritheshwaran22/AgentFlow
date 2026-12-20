# Public Deployment Preparation & Topology

> **Status:** Deployment manifests (`backend/Dockerfile`, Next.js same-origin rewrites, PostgreSQL migrations, `PUBLIC_DEMO_MODE` isolation, and rate limiting) are prepared and locally tested. **Actual external cloud hosting (Vercel/Render/Railway/hosted DB) has not been provisioned or verified from this local workspace.**

## 1. Recommended Public Portfolio Topology

Serve the Next.js frontend and FastAPI backend using **same-origin cookie routing**:

1. **Managed PostgreSQL 15–18 Database** (Neon, Supabase, RDS, or Render Postgres):
   - Provide `DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/<db>?sslmode=require`.
   - LangGraph `PostgresSaver` uses `CHECKPOINT_BACKEND=postgres` on the same PostgreSQL instance with advisory-lock cold-start safety (`pg_try_advisory_lock`).
   - Public hosted deployments **must not** rely on local SQLite files (`agentcore.db`).
2. **Backend Service (`backend/Dockerfile`)**:
   - Build and run from `backend/` using Python 3.10+.
   - Startup command runs Alembic migrations first, then launches Uvicorn:
     ```sh
     alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 2
     ```
   - Health check path: `GET /health` (returns HTTP `200` when PostgreSQL responds cleanly, `503` if degraded).
3. **Frontend Service (`frontend/`)** (e.g., Vercel or Node `next start`):
   - `frontend/next.config.ts` proxies `/health` and `/api/:path*` same-origin to `BACKEND_INTERNAL_URL` (falling back to `NEXT_PUBLIC_API_BASE_URL`), so `HttpOnly; SameSite=Lax` cookies and double-submit `X-CSRF-Token` validation work reliably on the frontend origin without cross-origin third-party cookie blockage.
   - Set `BACKEND_INTERNAL_URL=https://<your-backend-host>` on the frontend host.

## 2. Required Backend Environment Variables for Public Hosting

### Option A: Hosted Portfolio Demo (`PUBLIC_DEMO_MODE=true`)
Use this when public visitors test `/workspace` in isolated sandboxes while `/operations` remains locked behind operator-only credentials:

```env
ENVIRONMENT=development
AUTH_MODE=development
PUBLIC_DEMO_MODE=true
DATABASE_URL=postgresql+psycopg://...
CHECKPOINT_BACKEND=postgres
AUTO_RUN_MIGRATIONS=false
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
CORS_ORIGINS=https://<your-frontend-domain>
TRUSTED_PROXY_HOSTS=<proxy-ips-if-known>
APPROVAL_SIGNING_SECRET=<32+-byte-random-secret>
MCP_AUTH_TOKEN=<32+-byte-random-secret>
SESSION_SIGNING_SECRET=<32+-byte-random-secret>
DEV_REVIEWER_TOKENS=<strong-operator-secret>=ops-lead:reviewer
RATE_LIMIT_ENABLED=true
```

> Startup **fails closed** if `PUBLIC_DEMO_MODE=true` is combined with default dev secrets (`dev-reviewer-token`, `dev-admin-token`, `dev-mcp-token`, etc.) or wildcard `*` CORS origins.

### Option B: Strict OIDC Production (`ENVIRONMENT=production`)
Use this when an external OIDC Identity Provider (Auth0, Microsoft Entra ID, Keycloak, Cognito) authenticates both customers and reviewers:

```env
ENVIRONMENT=production
AUTH_MODE=oidc_jwt
PUBLIC_DEMO_MODE=false   # or true to enable isolated customer sandbox alongside OIDC reviewers
DATABASE_URL=postgresql+psycopg://...
CHECKPOINT_BACKEND=postgres
AUTO_RUN_MIGRATIONS=false
OIDC_ISSUER=https://<your-idp>/
OIDC_AUDIENCE=agentcore-api
OIDC_DISCOVERY_URL=https://<your-idp>/.well-known/openid-configuration
MCP_AUTH_TOKEN=<32+-byte-random-secret>
APPROVAL_SIGNING_SECRET=<32+-byte-random-secret>
SESSION_SIGNING_SECRET=<32+-byte-random-secret>
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
CORS_ORIGINS=https://<your-frontend-domain>
```

## 3. Optional Frontend Legal & Contact Environment Variables

Configure without touching code using `NEXT_PUBLIC_*`:

- `NEXT_PUBLIC_PROJECT_OWNER`
- `NEXT_PUBLIC_CONTACT_EMAIL`
- `NEXT_PUBLIC_PRIVACY_CONTACT_EMAIL`
- `NEXT_PUBLIC_HOSTING_PROVIDER`
- `NEXT_PUBLIC_DATABASE_PROVIDER`
- `NEXT_PUBLIC_GITHUB_URL`
- `NEXT_PUBLIC_LEGAL_EFFECTIVE_DATE`

## 4. Database Initialization & Optional Demo Seed

```sh
# 1. Apply versioned PostgreSQL schema migrations
alembic upgrade head

# 2. Optional: seed baseline demo account (allowed in PUBLIC_DEMO_MODE=true or local dev;
#    blocked when ENVIRONMENT=production without PUBLIC_DEMO_MODE=true)
python -m app.db.seed_demo
```

In `PUBLIC_DEMO_MODE=true`, visitors opening `/workspace` automatically receive an isolated per-visitor sandbox via `POST /api/v1/auth/demo/session` with fresh sample orders and subscription records.
