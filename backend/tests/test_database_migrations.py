from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from app.core.config import Settings
from app.db.checkpointer import (
    CheckpointerConnectionError,
    create_checkpointer,
    resolve_checkpoint_backend,
)
from app.db.migrations import upgrade_database_safely
from app.db.session import (
    build_engine,
    check_database_connectivity,
    normalize_libpq_database_url,
    normalize_sqlalchemy_database_url,
)


def test_alembic_fresh_database_creates_all_tables(tmp_path: Path):
    db_path = tmp_path / "fresh.db"
    db_url = f"sqlite:///{db_path}"

    upgrade_database_safely(db_url)

    eng = build_engine(db_url)
    try:
        tables = set(inspect(eng).get_table_names())
        assert {
            "alembic_version",
            "customers",
            "orders",
            "subscriptions",
            "refund_records",
            "action_executions",
            "used_approval_tokens",
            "workflow_traces",
        }.issubset(tables)
    finally:
        eng.dispose()


def test_alembic_upgrade_preserves_existing_sqlite_data(tmp_path: Path):
    db_path = tmp_path / "legacy_m5.db"
    db_url = f"sqlite:///{db_path}"

    # Simulate pre-Alembic Milestone 1-5 database with existing rows and no alembic_version
    eng = create_engine(db_url)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE customers (id VARCHAR(36) PRIMARY KEY, full_name VARCHAR(120) NOT NULL, email VARCHAR(255) NOT NULL, created_at DATETIME NOT NULL)"
                )
            )
            conn.execute(
                text(
                    "CREATE TABLE orders (id VARCHAR(36) PRIMARY KEY, order_number VARCHAR(32) NOT NULL, customer_id VARCHAR(36) NOT NULL, item_name VARCHAR(160) NOT NULL, amount NUMERIC(10,2) NOT NULL, currency VARCHAR(3) NOT NULL, status VARCHAR(20) NOT NULL, delivered_at DATETIME, created_at DATETIME NOT NULL)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO customers (id, full_name, email, created_at) VALUES ('c-legacy', 'Legacy User', 'legacy@example.com', '2026-12-01 00:00:00')"
                )
            )
    finally:
        eng.dispose()

    upgrade_database_safely(db_url)

    verify_eng = build_engine(db_url)
    try:
        tables = set(inspect(verify_eng).get_table_names())
        assert "used_approval_tokens" in tables
        assert "workflow_traces" in tables
        with verify_eng.connect() as conn:
            row = conn.execute(
                text("SELECT full_name, email FROM customers WHERE id = 'c-legacy'")
            ).fetchone()
            assert row == ("Legacy User", "legacy@example.com")
    finally:
        verify_eng.dispose()


def test_postgres_url_normalization_and_safe_failure():
    assert (
        normalize_sqlalchemy_database_url("postgres://user:secret@db:5432/agentcore")
        == "postgresql+psycopg://user:secret@db:5432/agentcore"
    )
    assert (
        normalize_libpq_database_url("postgresql+psycopg://user:secret@db:5432/agentcore")
        == "postgresql://user:secret@db:5432/agentcore"
    )

    pg_settings = Settings(
        database_url="postgresql+psycopg://user:supersecret@127.0.0.1:59999/nonexistent",
        db_connect_timeout_seconds=1,
    )
    assert resolve_checkpoint_backend(pg_settings) == "postgres"

    eng = build_engine(pg_settings.database_url, connect_timeout=1)
    try:
        ok, err = check_database_connectivity(eng)
        assert ok is False
        assert err is not None
        assert "supersecret" not in err
    finally:
        eng.dispose()

    with pytest.raises(CheckpointerConnectionError) as exc_info:
        create_checkpointer(pg_settings)
    assert "supersecret" not in str(exc_info.value)
