"""Production-guarded idempotent demo data seeder for local development & walkthroughs."""

from __future__ import annotations

import os
import sys
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.migrations import upgrade_database_safely
from app.db.session import SessionLocal, engine
from app.models.approval_token import UsedApprovalToken
from app.models.customer import Customer
from app.models.execution import ActionExecution
from app.models.order import Order, OrderStatus
from app.models.refund import RefundRecord
from app.models.subscription import Subscription, SubscriptionStatus
from app.models.trace import WorkflowTrace
from app.policy.types import ActorRole, PolicyActor

if TYPE_CHECKING:
    from app.services.agent_service import AgentOrchestrationService

DemoPersona = Literal["ananya", "rohan", "meera"]

BASELINE_EMAILS: tuple[str, ...] = (
    "asha.demo@example.com",
    "rohan.demo@example.com",
    "meera.demo@example.com",
)
BASELINE_THREAD_IDS: tuple[str, ...] = (
    "DEMO-THREAD-PENDING-1",
    "DEMO-THREAD-PENDING-2",
    "DEMO-THREAD-APPROVED-1",
    "DEMO-THREAD-REJECTED-1",
    "DEMO-THREAD-COMPLETED-1",
    "DEMO-THREAD-CANCELLED-1",
)

_PERSONA_NAMES: dict[str, str] = {
    "ananya": "Ananya Sharma (Demo)",
    "rohan": "Rohan Kulkarni (Demo)",
    "meera": "Meera Nair (Demo)",
}


def normalize_demo_persona(raw: str | None) -> DemoPersona:
    cleaned = (raw or "ananya").strip().lower()
    if cleaned in ("ananya", "rohan", "meera"):
        return cleaned  # type: ignore[return-value]
    return "ananya"


def _delete_checkpoints(agent_service: AgentOrchestrationService | None, thread_ids: list[str]) -> None:
    if agent_service is None or not thread_ids:
        return
    deleter = getattr(agent_service.checkpointer, "delete_thread", None)
    if not callable(deleter):
        return
    for tid in thread_ids:
        with suppress(Exception):
            deleter(tid)


def create_isolated_demo_customer_bundle(
    db: Session,
    *,
    persona: str = "ananya",
    agent_service: AgentOrchestrationService | None = None,
) -> Customer:
    """Create a visitor-isolated sandbox customer with realistic orders, subscriptions, and sample workflows."""
    resolved_persona = normalize_demo_persona(persona)
    tag = uuid4().hex[:8].upper()
    now = datetime.now(timezone.utc)

    customer = Customer(
        full_name=_PERSONA_NAMES[resolved_persona],
        email=f"visitor-{resolved_persona}-{tag.lower()}@example.com",
    )
    db.add(customer)
    db.flush()

    prefix = f"AC-D{tag[:5]}"
    sub_prefix = f"SUB-D{tag[:5]}"

    if resolved_persona == "rohan":
        sample_orders = [
            {
                "order_number": f"{prefix}-1",
                "item_name": "Gaming Headset",
                "amount": Decimal("1400.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=2),
            },
            {
                "order_number": f"{prefix}-2",
                "item_name": "Smart Webcam 4K",
                "amount": Decimal("2800.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=1),
            },
            {
                "order_number": f"{prefix}-3",
                "item_name": "Power Bank 20000mAh",
                "amount": Decimal("750.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=10),
            },
            {
                "order_number": f"{prefix}-4",
                "item_name": "Ergonomic Wireless Mouse",
                "amount": Decimal("1100.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=3),
            },
            {
                "order_number": f"{prefix}-5",
                "item_name": "Dual-Monitor VESA Arm",
                "amount": Decimal("3400.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=1),
            },
            {
                "order_number": f"{prefix}-6",
                "item_name": "Thunderbolt HDMI Hub",
                "amount": Decimal("2100.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=4),
            },
            {
                "order_number": f"{prefix}-7",
                "item_name": "Padded Laptop Sleeve",
                "amount": Decimal("850.00"),
                "status": OrderStatus.PLACED,
                "delivered_at": None,
            },
        ]
        sample_subs = [
            {
                "subscription_number": f"{sub_prefix}-1",
                "plan_name": "AgentCore Team Annual",
                "amount": Decimal("1499.00"),
                "status": SubscriptionStatus.ACTIVE,
                "current_period_end": now + timedelta(days=28),
            },
            {
                "subscription_number": f"{sub_prefix}-2",
                "plan_name": "AgentCore Starter Plan",
                "amount": Decimal("399.00"),
                "status": SubscriptionStatus.ACTIVE,
                "current_period_end": now + timedelta(days=14),
            },
        ]
    elif resolved_persona == "meera":
        sample_orders = [
            {
                "order_number": f"{prefix}-1",
                "item_name": "Mechanical Keyboard",
                "amount": Decimal("1200.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=2),
            },
            {
                "order_number": f"{prefix}-2",
                "item_name": "Acoustic Desk Panel Set",
                "amount": Decimal("2300.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=2),
            },
            {
                "order_number": f"{prefix}-3",
                "item_name": "USB-C Cable Kit",
                "amount": Decimal("900.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=11),
            },
            {
                "order_number": f"{prefix}-4",
                "item_name": "Desk Organizer Tray",
                "amount": Decimal("850.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=3),
            },
            {
                "order_number": f"{prefix}-5",
                "item_name": "Standing Desk Converter",
                "amount": Decimal("3100.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=1),
            },
            {
                "order_number": f"{prefix}-6",
                "item_name": "Portable SSD Enclosure",
                "amount": Decimal("950.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=4),
            },
            {
                "order_number": f"{prefix}-7",
                "item_name": "Studio Microphone Boom",
                "amount": Decimal("1350.00"),
                "status": OrderStatus.SHIPPED,
                "delivered_at": None,
            },
        ]
        sample_subs = [
            {
                "subscription_number": f"{sub_prefix}-1",
                "plan_name": "AgentCore Pro Monthly",
                "amount": Decimal("799.00"),
                "status": SubscriptionStatus.ACTIVE,
                "current_period_end": now + timedelta(days=21),
            },
            {
                "subscription_number": f"{sub_prefix}-2",
                "plan_name": "AgentCore Lite Plan",
                "amount": Decimal("299.00"),
                "status": SubscriptionStatus.ACTIVE,
                "current_period_end": now + timedelta(days=12),
            },
        ]
    else:
        # Default persona ("ananya"): covers eligible <= ₹1,500, high-value > ₹1,500,
        # expired 7-day window, shipped/undelivered, plus approved, pending, rejected,
        # and completed requests while keeping recent_refund_count == 1 (< threshold 2).
        sample_orders = [
            {
                "order_number": f"{prefix}-1",
                "item_name": "Mechanical Keyboard",
                "amount": Decimal("1200.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=2),
            },
            {
                "order_number": f"{prefix}-2",
                "item_name": "Noise-Cancelling Headphones",
                "amount": Decimal("2500.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=2),
            },
            {
                "order_number": f"{prefix}-3",
                "item_name": "USB-C Dock",
                "amount": Decimal("900.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=12),
            },
            {
                "order_number": f"{prefix}-4",
                "item_name": "27-inch USB-C Monitor",
                "amount": Decimal("2400.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=2),
            },
            {
                "order_number": f"{prefix}-5",
                "item_name": "Standing Desk Converter",
                "amount": Decimal("3200.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=1),
            },
            {
                "order_number": f"{prefix}-6",
                "item_name": "Studio Condenser Microphone",
                "amount": Decimal("2200.00"),
                "status": OrderStatus.DELIVERED,
                "delivered_at": now - timedelta(days=4),
            },
            {
                "order_number": f"{prefix}-7",
                "item_name": "Aluminum Laptop Stand",
                "amount": Decimal("1350.00"),
                "status": OrderStatus.SHIPPED,
                "delivered_at": None,
            },
        ]
        sample_subs = [
            {
                "subscription_number": f"{sub_prefix}-1",
                "plan_name": "AgentCore Pro Monthly",
                "amount": Decimal("799.00"),
                "status": SubscriptionStatus.ACTIVE,
                "current_period_end": now + timedelta(days=25),
            },
            {
                "subscription_number": f"{sub_prefix}-2",
                "plan_name": "AgentCore Starter Plan",
                "amount": Decimal("399.00"),
                "status": SubscriptionStatus.ACTIVE,
                "current_period_end": now + timedelta(days=15),
            },
        ]

    for item in sample_orders:
        db.add(
            Order(
                order_number=item["order_number"],
                customer_id=customer.id,
                item_name=item["item_name"],
                amount=item["amount"],
                currency="INR",
                status=item["status"],
                delivered_at=item["delivered_at"],
            )
        )
    for sub in sample_subs:
        db.add(
            Subscription(
                subscription_number=sub["subscription_number"],
                customer_id=customer.id,
                plan_name=sub["plan_name"],
                amount=sub["amount"],
                currency="INR",
                status=sub["status"],
                current_period_end=sub["current_period_end"],
            )
        )
    db.commit()
    db.refresh(customer)

    if agent_service is not None:
        _seed_visitor_workflows(
            agent_service=agent_service,
            customer_id=customer.id,
            persona=resolved_persona,
            prefix=prefix,
            sub_prefix=sub_prefix,
        )

    return customer


def _seed_visitor_workflows(
    *,
    agent_service: AgentOrchestrationService,
    customer_id: str,
    persona: DemoPersona,
    prefix: str,
    sub_prefix: str,
) -> None:
    actor = PolicyActor(role=ActorRole.CUSTOMER, actor_id=customer_id, is_authenticated=True)

    # 1. Completed subscription cancellation
    agent_service.submit_request(
        customer_id=customer_id,
        message=f"Please cancel subscription {sub_prefix}-2 at the end of billing period.",
        actor=actor,
        force_deterministic=True,
    )

    if persona == "meera":
        # Two completed refunds so repeated-refund risk review activates cleanly on further claims
        agent_service.submit_request(
            customer_id=customer_id,
            message=f"Please refund order {prefix}-4 for ₹850 wrong color variant.",
            actor=actor,
            force_deterministic=True,
        )
        agent_service.submit_request(
            customer_id=customer_id,
            message=f"Please refund order {prefix}-6 for ₹950 compatibility issue.",
            actor=actor,
            force_deterministic=True,
        )
        agent_service.submit_request(
            customer_id=customer_id,
            message=f"Please refund order {prefix}-5 for ₹3100 freight damage.",
            actor=actor,
            force_deterministic=True,
        )
        return

    if persona == "rohan":
        # Auto-completed refund (1 prior refund only)
        agent_service.submit_request(
            customer_id=customer_id,
            message=f"Please refund order {prefix}-4 for ₹1100 scroll wheel issue.",
            actor=actor,
            force_deterministic=True,
        )
        # Pending approval
        agent_service.submit_request(
            customer_id=customer_id,
            message=f"Please refund order {prefix}-5 for ₹3400 damaged hinge.",
            actor=actor,
            force_deterministic=True,
        )
        # Rejected by reviewer
        rej_run = agent_service.submit_request(
            customer_id=customer_id,
            message=f"Please refund order {prefix}-6 for ₹2100 open-box return.",
            actor=actor,
            force_deterministic=True,
        )
        if rej_run.status == "awaiting_approval":
            agent_service.resume_approval(
                thread_id=rej_run.thread_id,
                approved=False,
                reviewer="ops-lead",
                notes="Declined: serial number mismatch against return claim.",
            )
        return

    # Default persona ("ananya"): Approved (1 completed refund total), Pending, Rejected, Completed Cancellation
    approved_run = agent_service.submit_request(
        customer_id=customer_id,
        message=f"Please refund order {prefix}-4 for ₹2400 dead pixel defect.",
        actor=actor,
        force_deterministic=True,
    )
    if approved_run.status == "awaiting_approval":
        agent_service.resume_approval(
            thread_id=approved_run.thread_id,
            approved=True,
            reviewer="ops-lead",
            notes="Verified defect inspection; approved full simulated refund.",
        )

    rej_run = agent_service.submit_request(
        customer_id=customer_id,
        message=f"Please refund order {prefix}-6 for ₹2200 packaging scratch.",
        actor=actor,
        force_deterministic=True,
    )
    if rej_run.status == "awaiting_approval":
        agent_service.resume_approval(
            thread_id=rej_run.thread_id,
            approved=False,
            reviewer="ops-lead",
            notes="Declined: cosmetic outer box wear does not qualify under warranty.",
        )

    # Pending review (left interrupted in checkpointer for live approval testing)
    agent_service.submit_request(
        customer_id=customer_id,
        message=f"Please refund order {prefix}-5 for ₹3200 height lock malfunction.",
        actor=actor,
        force_deterministic=True,
    )


def reset_visitor_demo_sandbox(
    db: Session,
    customer_id: str,
    *,
    persona: str = "ananya",
    agent_service: AgentOrchestrationService | None = None,
) -> Customer:
    """Safely clear only the caller's isolated visitor sandbox and create a clean sample bundle."""
    existing = db.get(Customer, customer_id)
    if existing is not None and existing.email.startswith("visitor-"):
        trace_threads = list(
            db.scalars(
                select(WorkflowTrace.thread_id).where(WorkflowTrace.customer_id == customer_id)
            ).all()
        )
        exec_threads = list(
            db.scalars(
                select(ActionExecution.thread_id).where(
                    ActionExecution.customer_id == customer_id
                )
            ).all()
        )
        thread_ids = sorted(set(trace_threads + exec_threads))
        db.execute(delete(UsedApprovalToken).where(UsedApprovalToken.customer_id == customer_id))
        db.execute(delete(WorkflowTrace).where(WorkflowTrace.customer_id == customer_id))
        db.execute(delete(ActionExecution).where(ActionExecution.customer_id == customer_id))
        db.execute(delete(RefundRecord).where(RefundRecord.customer_id == customer_id))
        db.execute(delete(Order).where(Order.customer_id == customer_id))
        db.execute(delete(Subscription).where(Subscription.customer_id == customer_id))
        db.delete(existing)
        db.commit()
        _delete_checkpoints(agent_service, thread_ids)

    return create_isolated_demo_customer_bundle(
        db,
        persona=persona,
        agent_service=agent_service,
    )


def ensure_demo_baseline_seeded(
    agent_service: AgentOrchestrationService | None = None,
) -> int:
    """Idempotently seed baseline sample customers, orders, subscriptions, workflows, and audit logs."""
    now = datetime.now(timezone.utc)
    session_factory = agent_service.session_factory if agent_service is not None else SessionLocal

    with session_factory() as db:
        specs = [
            {
                "name": "Asha Kumar (Demo)",
                "email": "asha.demo@example.com",
                "orders": [
                    {
                        "order_number": "AC-DEMO-1001",
                        "item_name": "Mechanical Keyboard",
                        "amount": Decimal("1200.00"),
                        "status": OrderStatus.DELIVERED,
                        "delivered_at": now - timedelta(days=2),
                    },
                    {
                        "order_number": "AC-DEMO-1002",
                        "item_name": "Noise-Cancelling Headphones",
                        "amount": Decimal("2500.00"),
                        "status": OrderStatus.DELIVERED,
                        "delivered_at": now - timedelta(days=2),
                    },
                    {
                        "order_number": "AC-DEMO-1003",
                        "item_name": "USB-C Dock",
                        "amount": Decimal("900.00"),
                        "status": OrderStatus.DELIVERED,
                        "delivered_at": now - timedelta(days=12),
                    },
                ],
                "subs": [
                    {
                        "subscription_number": "SUB-DEMO-1001",
                        "plan_name": "AgentCore Pro Monthly",
                        "amount": Decimal("799.00"),
                        "status": SubscriptionStatus.ACTIVE,
                        "current_period_end": now + timedelta(days=25),
                    }
                ],
            },
            {
                "name": "Rohan Kulkarni (Demo)",
                "email": "rohan.demo@example.com",
                "orders": [
                    {
                        "order_number": "AC-DEMO-2001",
                        "item_name": "Ergonomic Wireless Mouse",
                        "amount": Decimal("1100.00"),
                        "status": OrderStatus.DELIVERED,
                        "delivered_at": now - timedelta(days=3),
                    },
                    {
                        "order_number": "AC-DEMO-2002",
                        "item_name": "Standing Desk Converter",
                        "amount": Decimal("3400.00"),
                        "status": OrderStatus.DELIVERED,
                        "delivered_at": now - timedelta(days=1),
                    },
                    {
                        "order_number": "AC-DEMO-2003",
                        "item_name": "27-inch USB-C Monitor",
                        "amount": Decimal("1450.00"),
                        "status": OrderStatus.SHIPPED,
                        "delivered_at": None,
                    },
                ],
                "subs": [
                    {
                        "subscription_number": "SUB-DEMO-2001",
                        "plan_name": "AgentCore Starter Plan",
                        "amount": Decimal("399.00"),
                        "status": SubscriptionStatus.ACTIVE,
                        "current_period_end": now + timedelta(days=18),
                    }
                ],
            },
            {
                "name": "Meera Nair (Demo)",
                "email": "meera.demo@example.com",
                "orders": [
                    {
                        "order_number": "AC-DEMO-3001",
                        "item_name": "Studio Condenser Microphone",
                        "amount": Decimal("2200.00"),
                        "status": OrderStatus.DELIVERED,
                        "delivered_at": now - timedelta(days=4),
                    },
                    {
                        "order_number": "AC-DEMO-3002",
                        "item_name": "Laptop Cooling Stand",
                        "amount": Decimal("1800.00"),
                        "status": OrderStatus.DELIVERED,
                        "delivered_at": now - timedelta(days=1),
                    },
                    {
                        "order_number": "AC-DEMO-3003",
                        "item_name": "Desk Mat XL",
                        "amount": Decimal("650.00"),
                        "status": OrderStatus.PLACED,
                        "delivered_at": None,
                    },
                ],
                "subs": [
                    {
                        "subscription_number": "SUB-DEMO-3001",
                        "plan_name": "AgentCore Team Workspace",
                        "amount": Decimal("1499.00"),
                        "status": SubscriptionStatus.ACTIVE,
                        "current_period_end": now + timedelta(days=19),
                    }
                ],
            },
        ]

        customer_by_email: dict[str, str] = {}
        new_orders = 0
        new_subs = 0

        for spec in specs:
            cust = db.scalar(select(Customer).where(Customer.email == spec["email"]))
            if cust is None:
                cust = Customer(full_name=spec["name"], email=spec["email"])
                db.add(cust)
                db.flush()
            customer_by_email[spec["email"]] = cust.id

            for item in spec["orders"]:
                if (
                    db.scalar(
                        select(Order).where(Order.order_number == item["order_number"])
                    )
                    is None
                ):
                    db.add(
                        Order(
                            order_number=item["order_number"],
                            customer_id=cust.id,
                            item_name=item["item_name"],
                            amount=item["amount"],
                            currency="INR",
                            status=item["status"],
                            delivered_at=item["delivered_at"],
                        )
                    )
                    new_orders += 1

            for sub in spec["subs"]:
                if (
                    db.scalar(
                        select(Subscription).where(
                            Subscription.subscription_number == sub["subscription_number"]
                        )
                    )
                    is None
                ):
                    db.add(
                        Subscription(
                            subscription_number=sub["subscription_number"],
                            customer_id=cust.id,
                            plan_name=sub["plan_name"],
                            amount=sub["amount"],
                            currency="INR",
                            status=sub["status"],
                            current_period_end=sub["current_period_end"],
                        )
                    )
                    new_subs += 1

        db.commit()

        existing_traces = set(
            db.scalars(
                select(WorkflowTrace.thread_id).where(
                    WorkflowTrace.thread_id.in_(BASELINE_THREAD_IDS)
                )
            ).all()
        )
        orders_state = {
            row.order_number: row.status
            for row in db.scalars(
                select(Order).where(
                    Order.order_number.in_(
                        ["AC-DEMO-1002", "AC-DEMO-2001", "AC-DEMO-2002", "AC-DEMO-3001", "AC-DEMO-3002"]
                    )
                )
            ).all()
        }
        sub_2001_status = db.scalar(
            select(Subscription.status).where(
                Subscription.subscription_number == "SUB-DEMO-2001"
            )
        )

    if agent_service is not None:
        asha_id = customer_by_email["asha.demo@example.com"]
        rohan_id = customer_by_email["rohan.demo@example.com"]
        meera_id = customer_by_email["meera.demo@example.com"]

        def _has_thread(tid: str) -> bool:
            return tid in existing_traces or agent_service.get_thread_status(tid) is not None

        if not _has_thread("DEMO-THREAD-COMPLETED-1") and orders_state.get("AC-DEMO-2001") == OrderStatus.DELIVERED:
            agent_service.submit_request(
                customer_id=rohan_id,
                thread_id="DEMO-THREAD-COMPLETED-1",
                message="Please refund order AC-DEMO-2001 for ₹1100 intermittent click issue.",
                actor=PolicyActor(role=ActorRole.CUSTOMER, actor_id=rohan_id, is_authenticated=True),
                force_deterministic=True,
            )

        if not _has_thread("DEMO-THREAD-APPROVED-1") and orders_state.get("AC-DEMO-2002") == OrderStatus.DELIVERED:
            res = agent_service.submit_request(
                customer_id=rohan_id,
                thread_id="DEMO-THREAD-APPROVED-1",
                message="Please refund order AC-DEMO-2002 for ₹3400 unstable lift cylinder.",
                actor=PolicyActor(role=ActorRole.CUSTOMER, actor_id=rohan_id, is_authenticated=True),
                force_deterministic=True,
            )
            if res.status == "awaiting_approval":
                agent_service.resume_approval(
                    thread_id="DEMO-THREAD-APPROVED-1",
                    approved=True,
                    reviewer="ops-lead",
                    notes="Verified delivery return photo; approved high-value refund.",
                )

        if not _has_thread("DEMO-THREAD-REJECTED-1") and orders_state.get("AC-DEMO-3001") == OrderStatus.DELIVERED:
            res = agent_service.submit_request(
                customer_id=meera_id,
                thread_id="DEMO-THREAD-REJECTED-1",
                message="Please refund order AC-DEMO-3001 for ₹2200 packaging scuff.",
                actor=PolicyActor(role=ActorRole.CUSTOMER, actor_id=meera_id, is_authenticated=True),
                force_deterministic=True,
            )
            if res.status == "awaiting_approval":
                agent_service.resume_approval(
                    thread_id="DEMO-THREAD-REJECTED-1",
                    approved=False,
                    reviewer="ops-lead",
                    notes="Declined: outer carton wear did not impact hardware functionality.",
                )

        if not _has_thread("DEMO-THREAD-CANCELLED-1") and sub_2001_status == SubscriptionStatus.ACTIVE:
            agent_service.submit_request(
                customer_id=rohan_id,
                thread_id="DEMO-THREAD-CANCELLED-1",
                message="Please cancel subscription SUB-DEMO-2001 at end of billing cycle.",
                actor=PolicyActor(role=ActorRole.CUSTOMER, actor_id=rohan_id, is_authenticated=True),
                force_deterministic=True,
            )

        if not _has_thread("DEMO-THREAD-PENDING-1") and orders_state.get("AC-DEMO-1002") == OrderStatus.DELIVERED:
            agent_service.submit_request(
                customer_id=asha_id,
                thread_id="DEMO-THREAD-PENDING-1",
                message="Please refund order AC-DEMO-1002 for ₹2500 left earcup audio distortion.",
                actor=PolicyActor(role=ActorRole.CUSTOMER, actor_id=asha_id, is_authenticated=True),
                force_deterministic=True,
            )

        if not _has_thread("DEMO-THREAD-PENDING-2") and orders_state.get("AC-DEMO-3002") == OrderStatus.DELIVERED:
            agent_service.submit_request(
                customer_id=meera_id,
                thread_id="DEMO-THREAD-PENDING-2",
                message="Please refund order AC-DEMO-3002 for ₹1800 bent fan bracket.",
                actor=PolicyActor(role=ActorRole.CUSTOMER, actor_id=meera_id, is_authenticated=True),
                force_deterministic=True,
            )

    return new_orders + new_subs


def restore_demo_baseline(
    agent_service: AgentOrchestrationService | None = None,
) -> dict[str, int]:
    """Safely reset only fixed baseline demo customers and workflows without affecting visitors."""
    session_factory = agent_service.session_factory if agent_service is not None else SessionLocal
    with session_factory() as db:
        baseline_customers = list(
            db.scalars(select(Customer).where(Customer.email.in_(BASELINE_EMAILS))).all()
        )
        cust_ids = [cust.id for cust in baseline_customers]

        thread_ids = set(BASELINE_THREAD_IDS)
        if cust_ids:
            thread_ids.update(
                db.scalars(
                    select(WorkflowTrace.thread_id).where(WorkflowTrace.customer_id.in_(cust_ids))
                ).all()
            )
            thread_ids.update(
                db.scalars(
                    select(ActionExecution.thread_id).where(
                        ActionExecution.customer_id.in_(cust_ids)
                    )
                ).all()
            )
            db.execute(delete(UsedApprovalToken).where(UsedApprovalToken.customer_id.in_(cust_ids)))
            db.execute(delete(WorkflowTrace).where(WorkflowTrace.customer_id.in_(cust_ids)))
            db.execute(delete(ActionExecution).where(ActionExecution.customer_id.in_(cust_ids)))
            db.execute(delete(RefundRecord).where(RefundRecord.customer_id.in_(cust_ids)))
            db.execute(delete(Order).where(Order.customer_id.in_(cust_ids)))
            db.execute(delete(Subscription).where(Subscription.customer_id.in_(cust_ids)))
            db.execute(delete(Customer).where(Customer.id.in_(cust_ids)))
        db.execute(
            delete(WorkflowTrace).where(WorkflowTrace.thread_id.in_(BASELINE_THREAD_IDS))
        )
        db.execute(
            delete(ActionExecution).where(ActionExecution.thread_id.in_(BASELINE_THREAD_IDS))
        )
        db.execute(
            delete(UsedApprovalToken).where(
                UsedApprovalToken.thread_id.in_(BASELINE_THREAD_IDS)
            )
        )
        db.commit()
        _delete_checkpoints(agent_service, sorted(thread_ids))

    seeded_count = ensure_demo_baseline_seeded(agent_service=agent_service)
    return {"seeded_records": seeded_count, "baseline_threads": len(BASELINE_THREAD_IDS)}


def seed_demo_data() -> int:
    """CLI entrypoint to seed demo customers, orders, subscriptions, and sample workflows."""
    env_flag = os.getenv("ENVIRONMENT", "").strip().lower()
    is_prod_env = settings.is_production or env_flag == "production"
    if is_prod_env and not settings.public_demo_mode:
        print(
            "ERROR: Demo data seeding is forbidden when ENVIRONMENT=production.",
            file=sys.stderr,
        )
        return 1

    upgrade_database_safely(settings.database_url, target_engine=engine)
    from app.services.agent_service import AgentOrchestrationService

    service = AgentOrchestrationService(session_factory=SessionLocal)
    try:
        added = ensure_demo_baseline_seeded(agent_service=service)
        print(f"Demo seed complete (new_records={added}).")
    finally:
        service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(seed_demo_data())
