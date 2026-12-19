# AgentCore Database & Migrations Guide

## 1. Supported Databases & Configuration

AgentCore uses environment-driven database configuration (`DATABASE_URL` in `backend/.env`):

- **PostgreSQL 18 (primary local & production database)**: Supports `postgresql://...`, `postgresql+psycopg://...`, or `postgresql+psycopg2://...` via SQLAlchemy (`app/db/session.py`).
  - `normalize_sqlalchemy_database_url()` automatically normalizes PostgreSQL URLs to `postgresql+psycopg://...` (compatible with installed `psycopg 3` on Python 3.10.11).
  - `normalize_libpq_database_url()` converts SQLAlchemy driver prefixes into standard libpq URIs (`postgresql://...`) for `PostgresSaver`.
  - Local credentials may be stored in OS-native `%APPDATA%\postgresql\pgpass.conf` (`~/.pgpass` on Linux/macOS) instead of hardcoding passwords in `.env`.
- **SQLite (optional lightweight fallback)**: `sqlite:///./agentcore.db` alongside SQLite LangGraph checkpoints (`./agentcore_checkpoints.sqlite`). Requires no external database server or Docker.

## 2. LangGraph Checkpointer Selection (`app/db/checkpointer.py`)

Controlled via `CHECKPOINT_BACKEND`:

- `auto` (default): Uses `PostgresSaver` (backed by `psycopg_pool.ConnectionPool` with `checkpointer.setup()`) whenever `CHECKPOINT_POSTGRES_URL` or a PostgreSQL `DATABASE_URL` is configured; otherwise uses `SqliteSaver`.
- `postgres`: Explicitly forces `PostgresSaver` and raises `CheckpointerConnectionError` immediately if PostgreSQL is unreachable (never falls back silently to SQLite).
- `sqlite`: Explicitly forces `SqliteSaver` at `CHECKPOINT_DB_PATH`.

## 3. Alembic Schema Migrations

Migration environment lives in `backend/alembic.ini` and `backend/migrations/`:

- `20261218_0001_initial_schema.py`: Baseline tables (`customers`, `orders`, `subscriptions`, `refund_records`, `action_executions`) and DB-level unique indexes (`uq_refund_records_active_order`, `ix_action_executions_idempotency_key`, `uq_action_executions_operation_key`).
- `20261218_0002_milestone6_traces_and_approval_tokens.py`: Adds `used_approval_tokens` (single-use approval proof `jti` ledger) and `workflow_traces` (structured workflow/MCP/latency observability).
- `20261219_0003_trace_summary_and_session_revocation.py`:
  - Creates `revoked_sessions` (`sid` primary key, `kind`, `expires_at` indexed, `revoked_at`) for server-side HttpOnly session revocation across restarts and workers.
  - Safely deduplicates any historical duplicate `workflow_traces` rows, enforces `unique=True` on `ix_workflow_traces_thread_id`, adds indexed thread summary columns (`workflow_status`, `customer_request`, `extracted_intent_json`, `intent_valid`, `extraction_source`, `policy_decision_json`, `policy_decisions_json`, `approval_status`, `approval_reviewer`, `approval_notes`, `execution_result_json`, `final_response`, `updated_at`), creates composite listing indexes, and backfills pre-0003 awaiting rows.

### CLI Commands (from `backend/`)

```powershell
# Apply all pending migrations cleanly
.\.venv\Scripts\alembic.exe upgrade head

# Check current revision
.\.venv\Scripts\alembic.exe current
```

### Preserving Existing Pre-Alembic SQLite Databases

`upgrade_database_safely()` in `app/db/migrations.py` inspects the target database on startup (`AUTO_RUN_MIGRATIONS=true`). If Milestone 1–5 tables already exist without an `alembic_version` table, it safely stamps `20261218_0001` before running `alembic upgrade head`, preserving all existing customer, order, subscription, refund, and execution rows without dropping or resetting data.

## 4. Backup, Restore & Retention Strategy

> Note: Local custom-format `pg_dump` / `pg_restore` against `agentcore_test` into a disposable PostgreSQL database (verifying Alembic `0003_trace_and_revocation`, all constraints/indexes, exact row counts, `revoked_sessions`, and paused workflow checkpoint recovery) is verified; automated offsite cloud backups and failover hardware remain untested in this local workspace.

### Backup & Restore (`pg_dump` / `pg_restore`)

```powershell
# Logical custom-format backup (host/port/user/db; password read via pgpass)
pg_dump -h 127.0.0.1 -p 5432 -U postgres -F c -f agentcore_backup.dump agentcore

# Non-destructive restore into a new clean target database
createdb -h 127.0.0.1 -p 5432 -U postgres agentcore_restored
pg_restore -h 127.0.0.1 -p 5432 -U postgres -d agentcore_restored agentcore_backup.dump
```

Always inspect `.\.venv\Scripts\alembic.exe current` and restore into a separate scratch database (`agentcore_restored`) before cutover rather than restoring over a live primary database.

### Record Retention & Cleanup Considerations

- **`revoked_sessions`**: Bounded automatically — expired rows (`expires_at <= now()`) are pruned cleanly via `cleanup_expired_revocations()` during logout events without touching active revocations.
- **`used_approval_tokens`**: **Do not delete aggressively.** Retain records well past `APPROVAL_PROOF_TTL_SECONDS` (e.g., retain at least 30–90 days for auditability) or archive by `used_at`; removing active or recently signed `jti` entries prior to proof `exp` would allow replay.
- **LangGraph checkpoints (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`)**: Completed thread checkpoints older than your compliance/audit retention window (and already summarized in `workflow_traces`) may be pruned by scheduled maintenance ONLY for threads where `workflow_status = 'completed'` and no `human_approval` interrupt is pending. Never delete checkpoints for `awaiting_approval` threads.

## 5. PostgreSQL & SQLite Verification Status

- **Live PostgreSQL 18.7 (`agentcore_test`, `agentcore`, and disposable validation databases)**: Verified real Alembic migrations (`0001` -> `0003`), PostgreSQL `PostgresSaver` checkpoints, non-blocking `pg_try_advisory_lock` concurrent cold-start safety across 4 Uvicorn workers, workflow restart recovery across workers, concurrent approval resumption serialization (`ThreadNotAwaitingApprovalError` under `pg_advisory_lock` + unique `ActionExecution` / `RefundRecord` / `WorkflowTrace` constraints), server-side `revoked_sessions` persistence across workers, and local `pg_dump` / `pg_restore` recovery into a disposable database.
- **SQLite fallback**: Verified with full automated unit/integration test suite (`tests/`) and existing rollback backups (`backend/agentcore.db` and `backend/agentcore_checkpoints.sqlite` preserved untouched).
- **Non-fallback failure behavior**: Verified in `tests/test_postgresql_integration.py` — unreachable PostgreSQL URLs raise `CheckpointerConnectionError` / `SQLAlchemyError` with credentials redacted.
