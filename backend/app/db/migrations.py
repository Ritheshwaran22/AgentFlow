
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.core.config import BACKEND_DIR
from app.db.session import build_engine, normalize_sqlalchemy_database_url

_PG_MIGRATION_LOCK_ID = 74291038410294


def build_alembic_config(database_url: str) -> Config:
    alembic_ini = BACKEND_DIR / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("path_separator", "os")
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", normalize_sqlalchemy_database_url(database_url))
    return cfg


def _run_upgrade(eng: Engine, database_url: str) -> None:
    inspector = inspect(eng)
    existing_tables = set(inspector.get_table_names())
    cfg = build_alembic_config(database_url)

    has_alembic_version = "alembic_version" in existing_tables
    has_legacy_tables = "customers" in existing_tables and "orders" in existing_tables

    # Pre-Alembic Milestone 1-5 database: stamp 0001_initial without resetting data,
    # then upgrade forward to head.
    if not has_alembic_version and has_legacy_tables:
        command.stamp(cfg, "0001_initial")

    command.upgrade(cfg, "head")


def upgrade_database_safely(
    database_url: str, *, target_engine: Engine | None = None
) -> None:
    """Run Alembic migrations while preserving existing pre-Alembic Milestone 1-5 databases."""
    eng = target_engine or build_engine(database_url)
    owns_engine = target_engine is None
    try:
        if eng.dialect.name == "postgresql":
            with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as lock_conn:
                lock_conn.execute(
                    text("SELECT pg_advisory_lock(:lock_id)"),
                    {"lock_id": _PG_MIGRATION_LOCK_ID},
                )
                try:
                    _run_upgrade(eng, database_url)
                finally:
                    lock_conn.execute(
                        text("SELECT pg_advisory_unlock(:lock_id)"),
                        {"lock_id": _PG_MIGRATION_LOCK_ID},
                    )
        else:
            _run_upgrade(eng, database_url)
    finally:
        if owns_engine:
            eng.dispose()
