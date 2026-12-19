# AgentCore — Milestone 6.1 Environment & Security Audit

**Audit Date:** 2026-12-18  
**Environment:** Windows 10/11, Python `3.10.11`, Node `v24.19.0`  
**Scope:** PostgreSQL & Alembic persistence, OIDC/JWKS token validation, and browser token storage security.

---

## 1. Infrastructure Availability Check

Direct inspection of this Windows host confirmed:
- `psql` CLI: **Not installed**
- `pg_ctl` / `C:\Program Files\PostgreSQL`: **Not installed** (`PG_DIR_EXISTS=False`)
- `docker`: **Not installed**
- TCP `localhost:5432`: **Not listening** (`TcpTestSucceeded=False`)
- Environment variables `DATABASE_URL` (PostgreSQL) / `AGENTCORE_TEST_POSTGRES_URL`: **Not set** (`backend/.env` uses `DATABASE_URL=sqlite:///./agentcore.db`)
- External OIDC Identity Provider (`OIDC_ISSUER`, `OIDC_JWKS_URL`): **Not configured**

**Implication:** Live PostgreSQL execution cannot run locally unless an external PostgreSQL URI is provided via environment variable (`AGENTCORE_TEST_POSTGRES_URL` or `DATABASE_URL`). SQLite test results must **never** be reported as PostgreSQL verification. Likewise, JWKS verification must be tested against a real local HTTP JWKS server while clearly noting that external live IdP testing remains unverified.

---

## 2. Database & Checkpointing Findings (`backend/app/db/`)

- **Engine & URL Normalization (`session.py`)**: `normalize_sqlalchemy_database_url` maps `postgres://` and `postgresql://` to `postgresql+psycopg://`; `normalize_libpq_database_url` strips driver suffixes for `PostgresSaver`. `pool_pre_ping=True` and `connect_timeout` are enabled.
- **No Silent Fallback (`checkpointer.py`)**: `resolve_checkpoint_backend` selects `"postgres"` whenever `DATABASE_URL` starts with `postgresql`/`postgres://`, and `create_checkpointer` raises `CheckpointerConnectionError` if connection fails rather than falling back to SQLite.
- **Gap to Harden / Verify**:
  - `check_database_connectivity()` protects `/health` (`503` if unreachable), and `main.py` lifespan calls `upgrade_database_safely()`. If PostgreSQL fails during startup, ensure errors remain credential-free and fail cleanly without falling back to SQLite.
  - Add a dedicated real PostgreSQL integration test suite (`tests/test_postgresql_integration.py`) gated strictly on `AGENTCORE_TEST_POSTGRES_URL` (plus explicit non-fallback failure tests against unreachable `postgresql+psycopg://` endpoints) so running against an actual PostgreSQL server verifies migrations, CRUD, rollbacks, DB unique constraints, concurrent duplicate races, `PostgresSaver` checkpoint persistence, and workflow recovery after service restart.

---

## 3. OIDC / JWKS Verification Findings (`backend/app/core/auth.py`)

- **Current Implementation**: `verify_oidc_jwt` uses `PyJWT` + `PyJWKClient(jwks_url, cache_keys=True)` and requires `["exp", "iss", "aud", "sub"]` claims.
- **Security Gaps Found**:
  1. **Algorithm Allowlisting & Key-Confusion Risk**: `OIDC_ALGORITHMS` defaults to `"RS256,ES256,HS256"`. When authenticating via JWKS or `OIDC_PUBLIC_KEY_PEM`, permitting symmetric `HS256` alongside asymmetric keys risks algorithm confusion if misconfigured, and `"none"` is not explicitly filtered from configured algorithms.
  2. **JWKS Client Hardening & Rotation Testing**: `_get_jwk_client` lacks explicit HTTP timeout (`timeout=5`) and bounded cache `lifespan`. Real HTTP JWKS verification — including signing-key selection by `kid`, key rotation (retiring old keys, introducing a new `kid`), and unknown-key rejection — has not yet been tested against a live HTTP JWKS endpoint.
  3. **Strict `nbf` (Not Before) & Claim Verification**: Verify explicit `verify_nbf=True`, `verify_exp=True`, `verify_iss=True`, `verify_aud=True`, and `leeway=0` enforcement across unit and JWKS integration tests.

---

## 4. Browser Authentication Token Security Findings (`frontend/src/`)

- **Current Implementation**:
  - `CustomerWorkspace.tsx` reads/writes optional customer Bearer JWTs in `window.sessionStorage.getItem("agentcore_customer_token")`.
  - `OperationsDashboard.tsx` stores reviewer tokens in `window.sessionStorage.getItem("agentcore_reviewer_token")`.
  - `frontend/src/lib/api.ts` attaches tokens in `Authorization` / `X-Reviewer-Token` headers from JavaScript memory/`sessionStorage`.
- **Security Gap**: Any XSS flaw or malicious script in the browser context can read `sessionStorage` and steal raw reviewer or OIDC tokens.
- **Target Hardening Architecture (HttpOnly Cookie + CSRF Protection)**:
  1. Introduce FastAPI auth session endpoints (`/api/v1/auth/reviewer/login`, `/api/v1/auth/reviewer/logout`, `/api/v1/auth/customer/login`, `/api/v1/auth/customer/logout`, `/api/v1/auth/session`).
  2. Validate credentials server-side on login and issue signed **HttpOnly** session cookies (`agentcore_reviewer_session`, `agentcore_customer_session`) with `SameSite=Lax` (configurable `SameSite` and `Secure` flag for HTTPS production vs local HTTP dev) plus `exp` bound to cookie lifetime and any underlying OIDC JWT expiration.
  3. Issue a paired non-HttpOnly `agentcore_csrf` token cookie and enforce `X-CSRF-Token` validation (constant-time `hmac.compare_digest` + same-origin check when `Origin` is present) on every cookie-authenticated state-changing HTTP request (`POST`, `PUT`, `PATCH`, `DELETE`).
  4. Remove all token storage from `window.sessionStorage` and `window.localStorage` in `frontend/src/`, using `credentials: "include"` and `GET /api/v1/auth/session` for refresh persistence.
  5. Keep stateless `Authorization: Bearer ...` support working for non-browser API clients and existing automated tests without weakening browser CSRF enforcement.

---

## 5. Planned Milestone 6.1 Implementation Sequence

1. **Phase 2 (PostgreSQL Verification & Guardrails)**: Verify no silent fallback in engine/checkpointer/startup, document exact Postgres setup, and add gated real-PostgreSQL integration suite (`tests/test_postgresql_integration.py`).
2. **Phase 3 (OIDC/JWKS Hardening & Testing)**: Harden algorithm allowlisting (no `"none"`, asymmetric-only for JWKS/PEM), `nbf`/`exp`/`iss`/`aud` strict checks, JWKS HTTP client timeout/cache refresh, and test against a real local HTTP JWKS server (`tests/test_jwks_auth.py`).
3. **Phase 4 (HttpOnly Cookie & CSRF Auth Migration)**: Implement `/api/v1/auth/*` cookie + CSRF endpoints on backend, integrate cookie/CSRF flow into Next.js `lib/api.ts`, `CustomerWorkspace.tsx`, and `OperationsDashboard.tsx`, and remove all `sessionStorage` token storage.
4. **Phase 5 & 6 (Security + Full Regression)**: Add regression tests (`tests/test_cookie_csrf_auth.py`), re-run Ruff, full pytest, evaluation runner, Next.js lint/typecheck/build, and live Playwright browser E2E tests (verifying cookie `HttpOnly`, zero tokens in `sessionStorage`, refresh persistence, CSRF rejection, logout, and session expiry).
5. **Phase 7 (Documentation & Report)**: Update `README.md`, `docs/security.md`, `docs/database.md`, and `docs/milestone_6_1_audit.md` and produce the structured final report.

---

## 6. Verification Matrix (Infrastructure Scope Separation)

| Area | Verification Method / Infrastructure Used | Status |
|---|---|---|
| Real PostgreSQL server integration (`tests/test_postgresql_integration.py`) | Requires `AGENTCORE_TEST_POSTGRES_URL` (`psql`/Docker absent locally) | **Not Verified (Skipped)** |
| PostgreSQL unreachable non-fallback & credential redaction | Real `build_engine` + `create_checkpointer` against closed Postgres TCP port | **Passed** |
| OIDC / JWKS validation, algorithm confusion ban, `nbf`/`exp`, key rotation | Local Python HTTP JWKS server (`127.0.0.1`) + PyJWT `RS256` tokens | **Passed** |
| External third-party SaaS OIDC Identity Provider | No external IdP configured | **Not Verified** |
| HttpOnly cookie sessions, `X-CSRF-Token`, session expiry, logout | FastAPI TestClient + SQLite + live Chromium (`Playwright`) browser E2E | **Passed** |
