from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


def normalize_sqlalchemy_database_url(raw_url: str) -> str:
    """Normalize PostgreSQL URLs to use psycopg v3 driver while preserving SQLite."""
    url = raw_url.strip().strip('"').strip("'")
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql+psycopg2://"):
        return url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql+asyncpg://"):
        return url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)
    return url


def normalize_libpq_database_url(raw_url: str) -> str:
    """Normalize SQLAlchemy PostgreSQL URLs to standard libpq form for PostgresSaver."""
    url = raw_url.strip().strip('"').strip("'")
    for prefix in (
        "postgresql+psycopg://",
        "postgresql+psycopg2://",
        "postgresql+asyncpg://",
        "postgres://",
    ):
        if url.startswith(prefix):
            return url.replace(prefix, "postgresql://", 1)
    return url


def build_engine(database_url: str, *, connect_timeout: int = 5) -> Engine:
    normalized = normalize_sqlalchemy_database_url(database_url)
    is_sqlite = normalized.startswith("sqlite")
    connect_args: dict[str, object] = (
        {"check_same_thread": False, "timeout": 30}
        if is_sqlite
        else {"connect_timeout": connect_timeout}
    )
    return create_engine(normalized, connect_args=connect_args, pool_pre_ping=True)


_engine_init_error: str | None = None
try:
    engine = build_engine(
        settings.database_url, connect_timeout=settings.db_connect_timeout_seconds
    )
except (SQLAlchemyError, ValueError, RuntimeError) as exc:  # pragma: no cover - malformed startup DSN guard
    _engine_init_error = f"Database configuration invalid ({type(exc).__name__})."
    engine = build_engine("sqlite:///:memory:")

SessionLocal = sessionmaker(
    bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
)


def check_database_connectivity(target_engine: Engine | None = None) -> tuple[bool, str | None]:
    """Verify database reachability without leaking connection credentials."""
    if target_engine is None and _engine_init_error is not None:
        return False, _engine_init_error
    eng = target_engine or engine
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, None
    except SQLAlchemyError as exc:
        return False, f"Database connectivity check failed ({type(exc).__name__})."


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
