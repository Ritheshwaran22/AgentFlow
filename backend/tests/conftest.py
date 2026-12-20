import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ["DATABASE_URL"] = "sqlite:///./test-agentcore.db"
os.environ["CHECKPOINT_BACKEND"] = "auto"
os.environ["CHECKPOINT_POSTGRES_URL"] = ""

from app.api.agent import get_agent_service
from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.services.agent_service import AgentOrchestrationService


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    test_engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False}
    )
    TestingSessionLocal = sessionmaker(
        bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=test_engine)
    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


@pytest.fixture()
def db_session(db_session_factory):
    session = db_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session_factory, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        settings, "checkpoint_db_path", str(tmp_path / "lifespan_checkpoints.sqlite")
    )
    agent_service = AgentOrchestrationService(
        session_factory=db_session_factory,
        checkpoint_db_path=str(tmp_path / "agent_checkpoints.sqlite"),
    )

    def override_get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    def override_get_agent_service():
        return agent_service

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_agent_service] = override_get_agent_service
    limiter = getattr(app.state, "rate_limiter", None)
    if limiter is not None:
        limiter.reset()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        agent_service.close()
