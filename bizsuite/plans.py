"""Subscription plans and the limits they enforce. None means unlimited."""
from __future__ import annotations

from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Customer, Invoice, Membership, Organization

PLANS: dict[str, dict] = {
    "free": {"label": "Free", "price_usd": 0, "members": 2, "customers": 50, "invoices_per_month": 20},
    "pro": {"label": "Pro", "price_usd": 19, "members": 10, "customers": 2000, "invoices_per_month": 500},
    "business": {"label": "Business", "price_usd": 49, "members": None, "customers": None, "invoices_per_month": None},
}


def usage(db: Session, org: Organization, today: date | None = None) -> dict:
    today = today or date.today()
    month_start = today.replace(day=1)
    return {
        "members": db.scalar(select(func.count()).select_from(Membership).where(Membership.organization_id == org.id)),
        "customers": db.scalar(select(func.count()).select_from(Customer).where(Customer.organization_id == org.id)),
        "invoices_per_month": db.scalar(
            select(func.count()).select_from(Invoice).where(
                Invoice.organization_id == org.id, Invoice.created_at >= month_start
            )
        ),
    }


def enforce(db: Session, org: Organization, resource: str) -> None:
    """Raise 402 if creating one more `resource` would exceed the workspace's plan."""
    limit = PLANS[org.plan][resource]
    if limit is None:
        return
    current = usage(db, org)[resource]
    if current >= limit:
        nice = resource.replace("_", " ")
        raise HTTPException(
            status_code=402,
            detail=f"Your {PLANS[org.plan]['label']} plan allows {limit} {nice}. Upgrade your plan to add more.",
        )
