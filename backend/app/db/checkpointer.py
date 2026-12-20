import sqlite3
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.config import Settings
from app.db.session import normalize_libpq_database_url

_PG_CHECKPOINTER_SETUP_LOCK_ID = 74291038410293


class CheckpointerConnectionError(RuntimeError):
    """Raised safely when the configured checkpoint store cannot be reached."""


@dataclass
class CheckpointerHandle:
    """Lifecycle-managed LangGraph checkpointer supporting SQLite and PostgreSQL."""

    saver: BaseCheckpointSaver
    backend: str
    list_thread_ids: Callable[[], list[str]]
    close: Callable[[], None]


def resolve_checkpoint_backend(app_settings: Settings) -> str:
    configured = app_settings.checkpoint_backend.strip().lower()
    if configured in ("sqlite", "postgres"):
        return configured
    db_url = app_settings.database_url.strip().lower()
    if db_url.startswith(("postgresql", "postgres://")):
        return "postgres"
    return "sqlite"


def create_checkpointer(
    app_settings: Settings,
    *,
    checkpoint_db_path_override: str | None = None,
) -> CheckpointerHandle:
    """Instantiate a durable LangGraph checkpointer for SQLite or PostgreSQL."""
    backend = (
        "sqlite"
        if checkpoint_db_path_override is not None
        else resolve_checkpoint_backend(app_settings)
    )

    if backend == "postgres":
        raw_pg_url = app_settings.checkpoint_postgres_url or app_settings.database_url
        conn_str = normalize_libpq_database_url(raw_pg_url)
        pool: ConnectionPool | None = None
        try:
            pool = ConnectionPool(
                conninfo=conn_str,
                min_size=0 if app_settings.is_serverless else 1,
                max_size=5 if app_settings.is_serverless else 10,
                open=True,
                timeout=float(app_settings.db_connect_timeout_seconds),
                kwargs={
                    "autocommit": True,
                    "prepare_threshold": 0,
                    "row_factory": dict_row,
                    "connect_timeout": app_settings.db_connect_timeout_seconds,
                },
            )
            # Serialize DDL initialization across concurrent workers using non-blocking
            # pg_try_advisory_lock: a blocking pg_advisory_lock holds a running query
            # virtualxid that deadlocks against PostgresSaver's CREATE INDEX CONCURRENTLY.
            with pool.connection() as setup_conn:
                deadline = time.monotonic() + max(
                    30.0, float(app_settings.db_connect_timeout_seconds) * 6.0
                )
                acquired = False
                while time.monotonic() < deadline:
                    row = setup_conn.execute(
                        "SELECT pg_try_advisory_lock(%s) AS locked",
                        (_PG_CHECKPOINTER_SETUP_LOCK_ID,),
                    ).fetchone()
                    if row and bool(row["locked"]):
                        acquired = True
                        break
                    time.sleep(0.05)
                if not acquired:
                    raise TimeoutError("Timed out acquiring PostgreSQL checkpointer setup lock.")
                try:
                    PostgresSaver(setup_conn).setup()
                finally:
                    setup_conn.execute(
                        "SELECT pg_advisory_unlock(%s)", (_PG_CHECKPOINTER_SETUP_LOCK_ID,)
                    )
            saver = PostgresSaver(pool)
        except Exception as exc:
            if pool is not None:
                with suppress(OSError, TimeoutError, RuntimeError):
                    pool.close()
            raise CheckpointerConnectionError(
                f"PostgreSQL checkpointer unavailable ({type(exc).__name__})."
            ) from exc

        def list_pg_threads() -> list[str]:
            with pool.connection() as conn:
                rows = conn.execute(
                    "SELECT thread_id FROM checkpoints GROUP BY thread_id ORDER BY MAX(checkpoint_id) DESC"
                ).fetchall()
                return [str(row["thread_id"]) for row in rows]

        return CheckpointerHandle(
            saver=saver,
            backend="postgres",
            list_thread_ids=list_pg_threads,
            close=pool.close,
        )

    db_path = checkpoint_db_path_override or app_settings.checkpoint_db_path
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()

    def list_sqlite_threads() -> list[str]:
        rows = conn.execute(
            "SELECT thread_id FROM checkpoints GROUP BY thread_id ORDER BY MAX(checkpoint_id) DESC"
        ).fetchall()
        return [str(row[0]) for row in rows]

    return CheckpointerHandle(
        saver=saver,
        backend="sqlite",
        list_thread_ids=list_sqlite_threads,
        close=conn.close,
    )
