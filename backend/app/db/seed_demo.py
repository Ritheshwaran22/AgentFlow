"""Production-guarded idempotent demo data seeder for local development & walkthroughs."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.core.config import settings
from app.db.migrations import upgrade_database_safely
from app.db.session import SessionLocal, engine
from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.models.subscription import Subscription, SubscriptionStatus


def seed_demo_data() -> int:
    """Seed one demo customer, three sample orders, and one active subscription."""
    env_flag = os.getenv("ENVIRONMENT", "").strip().lower()
    if settings.is_production or env_flag == "production":
        print(
            "ERROR: Demo data seeding is forbidden when ENVIRONMENT=production.",
            file=sys.stderr,
        )
        return 1

    upgrade_database_safely(settings.database_url, target_engine=engine)
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        customer = db.scalar(
            select(Customer).where(Customer.email == "asha.demo@example.com")
        )
        if customer is None:
            customer = Customer(
                full_name="Asha Kumar (Demo)",
                email="asha.demo@example.com",
            )
            db.add(customer)
            db.flush()

        sample_orders = [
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
        ]

        created_orders = 0
        for item in sample_orders:
            existing = db.scalar(
                select(Order).where(Order.order_number == item["order_number"])
            )
            if existing is None:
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
                created_orders += 1

        sub = db.scalar(
            select(Subscription).where(
                Subscription.subscription_number == "SUB-DEMO-1001"
            )
        )
        created_sub = 0
        if sub is None:
            db.add(
                Subscription(
                    subscription_number="SUB-DEMO-1001",
                    customer_id=customer.id,
                    plan_name="AgentCore Pro Monthly",
                    amount=Decimal("799.00"),
                    currency="INR",
                    status=SubscriptionStatus.ACTIVE,
                    current_period_end=now + timedelta(days=25),
                )
            )
            created_sub = 1

        db.commit()
        print(
            f"Demo seed complete: customer_id={customer.id} "
            f"(new_orders={created_orders}, new_subscriptions={created_sub})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(seed_demo_data())
