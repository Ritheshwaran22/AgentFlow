from __future__ import annotations

import os
import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.core.auth import is_session_revoked, revoke_session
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
from app.models.customer import Customer
from app.models.execution import ActionExecution
from app.models.order import Order, OrderStatus
from app.models.refund import RefundRecord
from app.models.trace import WorkflowTrace
from app.policy.types import (
    ActionType,
    ActorRole,
    PolicyActor,
    PolicyDecision,
    PolicyOutcome,
    ProposedAction,
)
from app.services.agent_service import (
    AgentOrchestrationService,
    ThreadNotAwaitingApprovalError,
)
from app.services.execution_service import SimulatedExecutionService


def _get_live_postgres_url() -> str | None:
    explicit = os.getenv("AGENTCORE_TEST_POSTGRES_URL", "").strip()
    if explicit:
        return explicit
    env_db = os.getenv("DATABASE_URL", "").strip()
    if env_db.lower().startswith(("postgresql", "postgres://")):
        return env_db
    return None


def test_postgresql_failure_never_silently_falls_back_to_sqlite_or_leaks_credentials():
    secret_pw = "super_secret_pg_pw_999"
    bad_pg_url = f"postgresql://agentcore:{secret_pw}@127.0.0.1:59999/agentcore_missing"

    assert (
        normalize_sqlalchemy_database_url(bad_pg_url)
        == f"postgresql+psycopg://agentcore:{secret_pw}@127.0.0.1:59999/agentcore_missing"
    )
    assert (
        normalize_libpq_database_url(f"postgresql+psycopg://agentcore:{secret_pw}@127.0.0.1:59999/db")
        == f"postgresql://agentcore:{secret_pw}@127.0.0.1:59999/db"
    )

    pg_settings = Settings(
        database_url=bad_pg_url,
        checkpoint_backend="auto",
        db_connect_timeout_seconds=1,
    )
    assert resolve_checkpoint_backend(pg_settings) == "postgres"

    engine = build_engine(bad_pg_url, connect_timeout=1)
    try:
        ok, err = check_database_connectivity(engine)
        assert ok is False
        assert err is not None
        assert secret_pw not in err

        with pytest.raises(CheckpointerConnectionError) as exc_info:
            create_checkpointer(pg_settings)
        assert secret_pw not in str(exc_info.value)

        with pytest.raises(SQLAlchemyError):
            upgrade_database_safely(bad_pg_url, target_engine=engine)
    finally:
        engine.dispose()


_LIVE_PG_URL = _get_live_postgres_url()
requires_live_postgres = pytest.mark.skipif(
    not _LIVE_PG_URL,
    reason="Live PostgreSQL instance unavailable (set AGENTCORE_TEST_POSTGRES_URL to run).",
)


@requires_live_postgres
def test_real_postgresql_migrations_crud_transactions_and_workflows():
    pg_url = _LIVE_PG_URL
    assert pg_url is not None

    engine = build_engine(pg_url, connect_timeout=5)
    pg_session_factory = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    pg_settings = Settings(
        database_url=pg_url,
        checkpoint_backend="postgres",
        checkpoint_postgres_url=pg_url,
    )

    try:
        upgrade_database_safely(pg_url, target_engine=engine)
        ok, err = check_database_connectivity(engine)
        assert ok is True, err

        with engine.connect() as conn:
            rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert rev == "0003_trace_and_revocation"

        now = datetime.now(timezone.utc)
        tag = str(int(now.timestamp() * 1000))

        # Transaction rollback safety check
        with pg_session_factory() as db:
            temp_cust = Customer(
                full_name=f"Rollback PG {tag}",
                email=f"rollback-{tag}@pg.example.com",
            )
            db.add(temp_cust)
            db.flush()
            temp_id = temp_cust.id
            db.rollback()
        with pg_session_factory() as db:
            assert db.get(Customer, temp_id) is None

        # Seed real records in PostgreSQL
        with pg_session_factory() as db:
            cust = Customer(
                full_name=f"PG User {tag}",
                email=f"pguser-{tag}@pg.example.com",
            )
            db.add(cust)
            db.flush()
            o_auto = Order(
                order_number=f"AC-PG-AUTO-{tag}",
                customer_id=cust.id,
                item_name="SSD Drive",
                amount=Decimal("1200.00"),
                currency="INR",
                status=OrderStatus.DELIVERED,
                delivered_at=now - timedelta(days=1),
            )
            o_high = Order(
                order_number=f"AC-PG-HIGH-{tag}",
                customer_id=cust.id,
                item_name="4K Monitor",
                amount=Decimal("3200.00"),
                currency="INR",
                status=OrderStatus.DELIVERED,
                delivered_at=now - timedelta(days=1),
            )
            o_rej = Order(
                order_number=f"AC-PG-REJ-{tag}",
                customer_id=cust.id,
                item_name="Laptop Dock",
                amount=Decimal("2800.00"),
                currency="INR",
                status=OrderStatus.DELIVERED,
                delivered_at=now - timedelta(days=1),
            )
            o_race = Order(
                order_number=f"AC-PG-RACE-{tag}",
                customer_id=cust.id,
                item_name="Webcam",
                amount=Decimal("900.00"),
                currency="INR",
                status=OrderStatus.DELIVERED,
                delivered_at=now - timedelta(days=1),
            )
            db.add_all([o_auto, o_high, o_rej, o_race])
            db.commit()
            cust_id = cust.id

        svc1 = AgentOrchestrationService(
            session_factory=pg_session_factory,
            app_settings=pg_settings,
        )
        try:
            # 1. Automatic refund
            auto_res = svc1.submit_request(
                customer_id=cust_id,
                message=f"Please refund ₹1200 for order {o_auto.order_number}",
            )
            assert auto_res.status == "completed"
            assert auto_res.execution_result is not None
            assert auto_res.execution_result["overall_status"] == "succeeded"

            # 2. Duplicate refund rejected after completion
            dup_res = svc1.submit_request(
                customer_id=cust_id,
                message=f"Please refund ₹1200 for order {o_auto.order_number}",
            )
            assert dup_res.policy_decision is not None
            assert dup_res.policy_decision["outcome"] == "REJECT"
            assert dup_res.execution_result is None

            # 3. Approval-required workflows paused in PostgresSaver
            paused_approve = svc1.submit_request(
                customer_id=cust_id,
                message=f"Please refund ₹3200 for order {o_high.order_number}",
            )
            assert paused_approve.status == "awaiting_approval"

            paused_reject = svc1.submit_request(
                customer_id=cust_id,
                message=f"Please refund ₹2800 for order {o_rej.order_number}",
            )
            assert paused_reject.status == "awaiting_approval"
        finally:
            svc1.close()

        # 4. Simulated backend restart: fresh AgentOrchestrationService resumes PostgresSaver state
        svc2 = AgentOrchestrationService(
            session_factory=pg_session_factory,
            app_settings=pg_settings,
        )
        try:
            resumed_ok = svc2.resume_approval(
                thread_id=paused_approve.thread_id,
                approved=True,
                reviewer="pg-ops-reviewer",
                notes="Approved after restart",
            )
            assert resumed_ok.status == "completed"
            assert resumed_ok.execution_result is not None
            assert resumed_ok.execution_result["overall_status"] == "succeeded"

            resumed_no = svc2.resume_approval(
                thread_id=paused_reject.thread_id,
                approved=False,
                reviewer="pg-ops-reviewer",
                notes="Declined after restart",
            )
            assert resumed_no.status == "completed"
            assert resumed_no.execution_result is None
        finally:
            svc2.close()

        # 5. Concurrent duplicate execution against PostgreSQL unique constraints
        decision = PolicyDecision(
            outcome=PolicyOutcome.ALLOW,
            action_type=ActionType.REFUND,
            reason_codes=[],
            explanation="Allowed",
            evaluated_at=now,
            requires_human_approval=False,
        )
        proposed = ProposedAction(
            action_type=ActionType.REFUND,
            customer_id=cust_id,
            order_number=o_race.order_number,
            refund_amount=Decimal("900.00"),
            currency="INR",
        )
        barrier = threading.Barrier(4)
        outcomes: list[str] = []
        lock = threading.Lock()

        def worker() -> None:
            with pg_session_factory() as worker_db:
                barrier.wait(timeout=5)
                res = SimulatedExecutionService.execute_actions(
                    worker_db,
                    thread_id=f"pg-race-thread-{tag}",
                    actions=[(proposed, decision)],
                    approval_status="not_required",
                )
                with lock:
                    outcomes.append(res.overall_status)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        assert outcomes.count("succeeded") == 1
        assert outcomes.count("duplicate_blocked") == 3

        # 6. Concurrent resume_approval race test on a single awaiting thread against PostgreSQL
        o_conc = Order(
            order_number=f"AC-PG-CONC-{tag}",
            customer_id=cust_id,
            item_name="PostgreSQL Concurrency Monitor",
            amount=Decimal("2800.00"),
            currency="INR",
            status=OrderStatus.DELIVERED,
            delivered_at=now - timedelta(days=1),
        )
        with pg_session_factory() as db:
            db.add(o_conc)
            db.commit()

        conc_svc = AgentOrchestrationService(
            session_factory=pg_session_factory,
            app_settings=pg_settings,
        )
        try:
            conc_paused = conc_svc.submit_request(
                customer_id=cust_id,
                message=f"Please refund ₹2800 for order {o_conc.order_number}",
                actor=PolicyActor(
                    role=ActorRole.CUSTOMER, actor_id=cust_id, is_authenticated=True
                ),
            )
            assert conc_paused.status == "awaiting_approval"

            resume_barrier = threading.Barrier(4)
            resume_successes: list[str] = []
            resume_conflicts: list[str] = []
            resume_errors: list[BaseException] = []
            resume_lock = threading.Lock()

            def resume_worker(idx: int) -> None:
                try:
                    resume_barrier.wait(timeout=10)
                    res = conc_svc.resume_approval(
                        thread_id=conc_paused.thread_id,
                        approved=True,
                        reviewer=f"pg-reviewer-{idx}",
                        notes="Concurrent approval race check",
                    )
                    with resume_lock:
                        resume_successes.append(res.status)
                except ThreadNotAwaitingApprovalError as exc:
                    with resume_lock:
                        resume_conflicts.append(str(exc))
                except (RuntimeError, SQLAlchemyError, ValueError, TimeoutError) as exc:
                    with resume_lock:
                        resume_errors.append(exc)

            race_threads = [
                threading.Thread(target=resume_worker, args=(i,)) for i in range(4)
            ]
            for t in race_threads:
                t.start()
            for t in race_threads:
                t.join(timeout=20)

            assert not resume_errors
            assert resume_successes == ["completed"]
            assert len(resume_conflicts) == 3

            with pg_session_factory() as db:
                trace_cnt = db.scalar(
                    select(func.count(WorkflowTrace.id)).where(
                        WorkflowTrace.thread_id == conc_paused.thread_id
                    )
                )
                exec_cnt = db.scalar(
                    select(func.count(ActionExecution.id)).where(
                        ActionExecution.thread_id == conc_paused.thread_id
                    )
                )
                refund_cnt = db.scalar(
                    select(func.count(RefundRecord.id)).where(
                        RefundRecord.order_id == o_conc.id
                    )
                )
                assert trace_cnt == 1
                assert exec_cnt == 1
                assert refund_cnt == 1

                # Verify PostgreSQL session revocation persistence
                revoke_sid = f"pg-sid-{tag}"
                assert is_session_revoked(db, revoke_sid) is False
                revoke_session(
                    db,
                    sid=revoke_sid,
                    kind="reviewer",
                    expires_at=now + timedelta(hours=1),
                )
                assert is_session_revoked(db, revoke_sid) is True
        finally:
            conc_svc.close()

        # 5. Concurrent checkpointer cold-startup lock serialization across 4 simultaneous initializers
        cp_settings = Settings(
            database_url=pg_url,
            checkpoint_backend="postgres",
            checkpoint_postgres_url=pg_url,
            db_connect_timeout_seconds=5,
        )
        cp_barrier = threading.Barrier(4)
        cp_handles = []
        cp_errors: list[BaseException] = []
        cp_lock = threading.Lock()

        def init_cp() -> None:
            try:
                cp_barrier.wait(timeout=10)
                handle = create_checkpointer(cp_settings)
                with cp_lock:
                    cp_handles.append(handle)
            except BaseException as exc:  # noqa: BLE001 - capture exact failure for assertion
                with cp_lock:
                    cp_errors.append(exc)

        cp_threads = [threading.Thread(target=init_cp) for _ in range(4)]
        for t in cp_threads:
            t.start()
        for t in cp_threads:
            t.join(timeout=20)
        for h in cp_handles:
            h.close()
        assert not cp_errors, cp_errors
        assert len(cp_handles) == 4
    finally:
        engine.dispose()
