from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from ..deps import Tenant, tenant
from ..models import Appointment, Customer, Invoice, Payment
from .invoices import display_status, totals

router = APIRouter(prefix="/api/orgs/{org_id}/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(t: Tenant = Depends(tenant)):
    today = date.today()
    month_start = today.replace(day=1)
    invoices = t.db.scalars(select(Invoice).where(Invoice.organization_id == t.org.id, Invoice.status != "void")).all()

    outstanding = overdue = 0
    overdue_count = 0
    for inv in invoices:
        bal = totals(inv)["balance_cents"]
        if inv.status in ("sent",):
            outstanding += bal
            if display_status(inv, today) == "overdue":
                overdue += bal
                overdue_count += 1

    # Revenue = payments received, by month for the last 6 months
    six_months_ago = (month_start - timedelta(days=155)).replace(day=1)
    payments = t.db.execute(
        select(Payment.paid_on, Payment.amount_cents)
        .join(Invoice, Invoice.id == Payment.invoice_id)
        .where(Invoice.organization_id == t.org.id, Payment.paid_on >= six_months_ago)
    ).all()
    by_month: dict[str, int] = defaultdict(int)
    for paid_on, amount in payments:
        by_month[paid_on.strftime("%Y-%m")] += amount
    months = []
    cursor = six_months_ago
    while cursor <= today:
        key = cursor.strftime("%Y-%m")
        months.append({"month": key, "revenue_cents": by_month.get(key, 0)})
        cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)

    now = datetime.now()
    upcoming = t.db.scalars(
        select(Appointment).where(
            Appointment.organization_id == t.org.id, Appointment.status == "scheduled", Appointment.starts_at >= now
        ).order_by(Appointment.starts_at).limit(5)
    ).all()

    return {
        "currency": t.org.currency,
        "revenue_this_month_cents": by_month.get(today.strftime("%Y-%m"), 0),
        "outstanding_cents": outstanding,
        "overdue_cents": overdue,
        "overdue_invoices": overdue_count,
        "customers": t.db.scalar(select(func.count()).select_from(Customer).where(Customer.organization_id == t.org.id)),
        "new_customers_this_month": t.db.scalar(
            select(func.count()).select_from(Customer).where(
                Customer.organization_id == t.org.id, Customer.created_at >= month_start)
        ),
        "revenue_by_month": months,
        "upcoming_appointments": [
            {"id": a.id, "title": a.title, "starts_at": a.starts_at, "customer": a.customer.name if a.customer else None}
            for a in upcoming
        ],
    }
