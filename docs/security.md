# AgentCore Security Model

## 1. Authentication & Mode Separation

AgentCore supports two explicit modes configured via `ENVIRONMENT` and `AUTH_MODE` in `app/core/config.py`:

1. **`development` mode (`ENVIRONMENT=development`, `AUTH_MODE=development`)**
   - Intended strictly for local development without an external Identity Provider.
   - Customer endpoints accept `X-Customer-Id` scoping or an OIDC Bearer JWT (verified if supplied).
   - Reviewer endpoints accept tokens listed in `DEV_REVIEWER_TOKENS` (`X-Reviewer-Token` or `Authorization: Bearer`) or valid OIDC JWTs.
   - Development fallback tokens and secrets (`DEV_MCP_TOKEN`, `DEV_APPROVAL_SIGNING_SECRET`) are **ignored** whenever `ENVIRONMENT=production` or `AUTH_MODE=oidc_jwt`.

2. **Production / OIDC mode (`AUTH_MODE=oidc_jwt` or `ENVIRONMENT=production`)**
   - Every customer, order, subscription, thread, trace, and evaluation endpoint requires a verified Bearer JWT or signed HttpOnly browser session cookie derived from a verified JWT (`iss`, `aud`, `exp`, `sub`, and `nbf` enforced with `leeway=0`; `alg=none` rejected).
   - Signature verification uses configured JWKS (`OIDC_JWKS_URL`, asymmetric algorithms only — `HS256` rejected against JWKS/PEM to block key confusion, with automatic single-retry JWKS refresh on key rotation / unknown `kid`), PEM public key (`OIDC_PUBLIC_KEY_PEM`), or symmetric `OIDC_JWT_SECRET`.
   - `validate_security_configuration()` runs during FastAPI lifespan startup and **refuses to boot** (`SecurityConfigurationError`) in `production` if `AUTH_MODE` is not `oidc_jwt`, OIDC settings are incomplete, or `MCP_AUTH_TOKEN`, `APPROVAL_SIGNING_SECRET`, or `SESSION_SIGNING_SECRET` are missing/default.

3. **HttpOnly Browser Cookie, Session Revocation & CSRF Protection (`POST /api/v1/auth/*`)**
   - Browser sessions in Next.js (`CustomerWorkspace` and `OperationsDashboard`) exchange credentials via `POST /api/v1/auth/customer/login` and `POST /api/v1/auth/reviewer/login` into HMAC-signed **HttpOnly** session cookies (`agentcore_customer_session`, `agentcore_reviewer_session`) containing a unique session ID (`sid`) with `SameSite=Lax` (and `Secure=True` when `ENVIRONMENT=production` or `COOKIE_SECURE=true`).
   - Zero authentication tokens are stored in `window.sessionStorage`, `window.localStorage`, or placed in URLs.
   - **Server-side session revocation**: `/api/v1/auth/customer/logout` and `/api/v1/auth/reviewer/logout` persist `sid` into `revoked_sessions` (no raw cookie/token stored). Every cookie verification check (`require_authorized_reviewer`, `require_caller_principal`, `/auth/session`) rejects revoked `sid`s across backend restarts and multiple workers until `expires_at` passes and `cleanup_expired_revocations()` prunes the stale row.
   - All cookie-authenticated unsafe mutations (`POST`, `PUT`, `PATCH`, `DELETE`) require a valid `Origin` check against allowed origins and an `X-CSRF-Token` header matching both the `agentcore_csrf` cookie and the `csrf_hash` bound inside the HttpOnly session cookie.

4. **CORS & HTTP Security Headers (`app/main.py`)**
   - `CORSMiddleware` restricts methods to `["GET", "POST", "OPTIONS"]`, explicitly enumerates allowed headers (`Authorization`, `Content-Type`, `X-Customer-Id`, `X-Reviewer-Token`, `X-CSRF-Token`, `X-Correlation-Id`), and forbids wildcard `*` origins when credentials are enabled (`SecurityConfigurationError` in production).
   - Security middleware sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, restrictive `Content-Security-Policy` (`default-src 'none'; frame-ancestors 'none'` on API endpoints; strict `/docs` CSP), and `Strict-Transport-Security` when `ENVIRONMENT=production`.

## 2. Authorization & Anti-Escalation Controls

- **Ownership enforcement**: Server resolves `AuthPrincipal` from verified tokens (`assert_customer_access`). Customers can never query or mutate another customer's orders, subscriptions, policy evaluations (`POST /api/v1/policy/evaluate`), or agent conversation threads (`HTTP 401`/`403`), and `OWNERSHIP_MISMATCH` responses never leak order or subscription metadata.
- **Reviewer RBAC**: Approval queue (`/agent/threads` without `customer_id`), `/agent/threads/{id}/approval`, `/agent/reviewer/me`, `/agent/executions`, `/agent/traces*`, and `/agent/evaluations/latest` require `reviewer` or `admin` role verified server-side.
- **Self-approval ban**: `/agent/threads/{thread_id}/approval` explicitly rejects approval attempts when `reviewer_principal.reviewer_id == existing.customer_id` (`HTTP 403`), even if an attacker carries both `customer` and `reviewer` roles.
- **Never trust request bodies**: `actor` on `/policy/evaluate` and `/agent/requests`, `customer_id` (when pinned to JWT claim), `reviewer` strings inside approval JSON bodies, stale `evaluated_at` timestamps, and forged `approval_status` fields are ignored or overridden by server-verified identity and authoritative server UTC time.

## 3. Cryptographic Single-Use Approval Proofs

When an authorized reviewer approves a `REQUIRE_APPROVAL` thread:

1. `AgentOrchestrationService.resume_approval()` mints an HMAC-SHA256 proof token encoding `{jti, thread_id, customer_id, reviewer_id, iat, exp}`.
2. Before `execute_refund` or `cancel_subscription` writes to the database, `verify_and_consume_approval_proof()`:
   - Validates signature, `exp` TTL (`APPROVAL_PROOF_TTL_SECONDS`, default 300s), `thread_id`, `customer_id`, `reviewer_id`, and non-self-approval (`reviewer_id != customer_id`).
   - Inserts `jti` into `used_approval_tokens` (enforced by a unique database constraint), immediately blocking replay attacks.
3. Both MCP operational tools re-run `evaluate_proposed_action()` against live database rows and authoritative server UTC time (`self.clock()`) immediately prior to `SimulatedExecutionService.execute_actions()`, blocking approvals whose 7-day return window or approval TTL expired before execution.

## 4. Database Idempotency & LLM Boundaries

- `action_executions` enforces DB-level uniqueness on both `idempotency_key` (per thread+action+target) and `operation_key` (active refund per order/thread), serialized safely under concurrent execution races.
- `ExtractedIntent` uses `ConfigDict(extra="forbid")`, rejecting any LLM payload that tries to smuggle `customer_id`, `policy_decision`, or extra control keys.
- Structured JSON logs (`app/core/logging.py`) mask `Bearer` tokens, `api_key`, `secret`, `password`, `approval_proof`, `Authorization`, `X-Reviewer-Token`, and email local-parts.

## 5. Connecting an External Identity Provider

To integrate Auth0, Keycloak, Cognito, Microsoft Entra ID, or Google Identity:

1. Create an OIDC application / API audience (`agentcore-api`).
2. Issue customer tokens with `"roles": ["customer"]` and `"customer_id": "<uuid>"` (or map `sub` directly to `customers.id`).
3. Issue operations reviewer tokens with `"roles": ["reviewer"]` (or `"admin"`), never sharing the same subject ID as customer accounts.
4. Configure backend `.env`:
   - `ENVIRONMENT=production`
   - `AUTH_MODE=oidc_jwt`
   - `OIDC_ISSUER=https://your-idp.example.com/`
   - `OIDC_AUDIENCE=agentcore-api`
   - Either `OIDC_DISCOVERY_URL=https://your-idp.example.com/.well-known/openid-configuration` or `OIDC_JWKS_URL=https://your-idp.example.com/.well-known/jwks.json` (HTTPS enforced in `ENVIRONMENT=production`; optionally `OIDC_CA_BUNDLE` for private/custom root CAs)
   - `TRUSTED_PROXY_HOSTS=127.0.0.1,::1` (or your reverse-proxy loopback/ingress CIDR)
   - Strong random secrets for `MCP_AUTH_TOKEN`, `APPROVAL_SIGNING_SECRET`, and `SESSION_SIGNING_SECRET`.
   - Set `COOKIE_SECURE=true` over HTTPS.

## 6. Deployment Cookie Topology & Dependencies

- **Recommended production deployment**: Serve Next.js and FastAPI under the **same site / reverse proxy** over **HTTPS** (e.g., `https://app.example.com/` -> Next.js, `https://app.example.com/api/*` or Next.js BFF rewrite -> FastAPI behind `ProxyHeadersMiddleware`), keeping `COOKIE_SAMESITE=lax`, `COOKIE_SECURE=true` (enforced automatically in `ENVIRONMENT=production`), `TRUSTED_PROXY_HOSTS` locked to the proxy address, and `CORS_ORIGINS=https://app.example.com`.
- **Cross-origin warning**: Cross-origin browser cookies (`frontend.example.com` -> `api.example.com` with `SameSite=None; Secure`) have **not** been tested against a live cross-origin HTTPS deployment and are blocked on browsers restricting third-party cookies. Use a same-site reverse proxy or Next.js BFF proxy for production.
- **Dependency pinning & lockfile strategy**: `frontend/package-lock.json` locks exact npm transitive versions (`next` 15.5.31 currently triggers two `npm audit` advisories in nested `postcss <=8.5.22` whose upstream fix requires Next 16). `backend/pyproject.toml` declares major-bounded semver ranges (`requires-python >=3.10`); before deploying to staging/production, freeze exact vetted wheel hashes via `pip freeze > requirements.lock` (or `uv.lock`) and run `pip-audit` against PyPI/OSV in CI.

## 7. Verification Scope vs Unverified External Integrations

- **Simulated execution only**: `SimulatedExecutionService` updates internal tables (`refund_records`, `orders`, `subscriptions`) without calling Stripe/Razorpay or issuing webhook reconciliation.
- **Verified locally (controlled harnesses)**: HTTPS OIDC discovery + `kid` JWKS rotation + `HttpOnly`/`Secure`/`SameSite=Lax` cookies + CSRF + session revocation against a local HTTPS test IdP (`OIDC_CA_BUNDLE`); OpenAI and Gemini HTTP protocol/retry/malformed-response handling against a local mock LLM HTTP server; local TLS 1.2+ reverse proxy routing Next.js + FastAPI with HSTS, `308` HTTP->HTTPS redirect, strict CORS, and `ProxyHeadersMiddleware`; and 4-worker Uvicorn concurrency against PostgreSQL 18.7 (`agentcore_phase4_test`).
- **Unverified external integrations**:
  - Live external OIDC Identity Provider (Auth0 / Keycloak / Entra ID) hosted login flow.
  - Live hosted LLM provider accuracy and rate-limit behavior (`LLM_PROVIDER=openai|gemini`).
  - Public internet DNS/ACME TLS termination, managed cloud multi-node deployment, and scheduled offsite backups.
