from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from .. import plans
from ..deps import Tenant, get_owned, tenant
from ..models import Customer, Invoice, InvoiceLine, Item, Payment
from ..schemas import InvoiceIn, InvoiceOut, LineOut, PaymentIn, PaymentOut

router = APIRouter(prefix="/api/orgs/{org_id}/invoices", tags=["invoices"])


def totals(inv: Invoice) -> dict:
    subtotal = sum(l.quantity * l.unit_price_cents for l in inv.lines)
    tax = round(subtotal * float(inv.tax_rate) / 100)
    paid = sum(p.amount_cents for p in inv.payments)
    return {"subtotal_cents": subtotal, "tax_cents": tax, "total_cents": subtotal + tax,
            "paid_cents": paid, "balance_cents": subtotal + tax - paid}


def display_status(inv: Invoice, today: date | None = None) -> str:
    if inv.status == "sent" and inv.due_date < (today or date.today()):
        return "overdue"
    return inv.status


def to_out(inv: Invoice) -> InvoiceOut:
    return InvoiceOut(
        id=inv.id, number=inv.number, status=display_status(inv), customer_id=inv.customer_id,
        customer_name=inv.customer.name, issue_date=inv.issue_date, due_date=inv.due_date,
        tax_rate=float(inv.tax_rate), notes=inv.notes,
        lines=[LineOut.model_validate(l) for l in inv.lines],
        payments=[PaymentOut.model_validate(p) for p in inv.payments],
        **totals(inv),
    )


@router.get("", response_model=list[InvoiceOut])
def list_invoices(t: Tenant = Depends(tenant), status: str | None = None, customer_id: int | None = None):
    stmt = select(Invoice).where(Invoice.organization_id == t.org.id)
    if customer_id:
        stmt = stmt.where(Invoice.customer_id == customer_id)
    rows = [to_out(i) for i in t.db.scalars(stmt.order_by(Invoice.id.desc())).all()]
    return [r for r in rows if status is None or r.status == status]


@router.post("", response_model=InvoiceOut, status_code=201)
def create_invoice(body: InvoiceIn, t: Tenant = Depends(tenant)):
    customer = get_owned(t, Customer, body.customer_id, "Customer")
    plans.enforce(t.db, t.org, "invoices_per_month")
    issue = body.issue_date or date.today()
    org = t.org
    inv = Invoice(
        organization_id=org.id, customer_id=customer.id,
        number=f"{org.invoice_prefix}-{org.next_invoice_number:05d}",
        issue_date=issue, due_date=issue + timedelta(days=body.due_in_days),
        tax_rate=org.tax_rate if body.tax_rate is None else body.tax_rate, notes=body.notes,
    )
    org.next_invoice_number += 1
    for line in body.lines:
        if line.item_id is not None:
            item = get_owned(t, Item, line.item_id, "Item")
            if item.stock is not None:
                if item.stock < line.quantity:
                    raise HTTPException(409, f"Only {item.stock} of {item.name} in stock")
                item.stock -= line.quantity
            inv.lines.append(InvoiceLine(
                item_id=item.id, description=line.description or item.name, quantity=line.quantity,
                unit_price_cents=item.price_cents if line.unit_price_cents is None else line.unit_price_cents,
            ))
        else:
            inv.lines.append(InvoiceLine(description=line.description, quantity=line.quantity,
                                         unit_price_cents=line.unit_price_cents))
    t.db.add(inv)
    t.log(f"Created invoice {inv.number} for {customer.name}")
    t.db.commit()
    return to_out(inv)


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: int, t: Tenant = Depends(tenant)):
    return to_out(get_owned(t, Invoice, invoice_id, "Invoice"))


@router.post("/{invoice_id}/send", response_model=InvoiceOut)
def mark_sent(invoice_id: int, t: Tenant = Depends(tenant)):
    """Mark as sent. Plug an email provider in here to actually deliver it."""
    inv = get_owned(t, Invoice, invoice_id, "Invoice")
    if inv.status != "draft":
        raise HTTPException(409, f"Invoice is already {inv.status}")
    inv.status = "sent"
    t.log(f"Sent invoice {inv.number}")
    t.db.commit()
    return to_out(inv)


@router.post("/{invoice_id}/payments", response_model=InvoiceOut, status_code=201)
def record_payment(invoice_id: int, body: PaymentIn, t: Tenant = Depends(tenant)):
    inv = get_owned(t, Invoice, invoice_id, "Invoice")
    if inv.status in ("void", "paid"):
        raise HTTPException(409, f"Invoice is {inv.status}")
    balance = totals(inv)["balance_cents"]
    if body.amount_cents > balance:
        raise HTTPException(400, f"Payment is more than the balance due ({balance} cents)")
    inv.payments.append(Payment(amount_cents=body.amount_cents, method=body.method,
                                reference=body.reference, paid_on=body.paid_on or date.today()))
    if body.amount_cents == balance:
        inv.status = "paid"
    elif inv.status == "draft":
        inv.status = "sent"
    t.log(f"Recorded payment of {body.amount_cents / 100:.2f} on {inv.number}")
    t.db.commit()
    return to_out(inv)


@router.post("/{invoice_id}/void", response_model=InvoiceOut)
def void_invoice(invoice_id: int, t: Tenant = Depends(tenant)):
    t.require("admin")
    inv = get_owned(t, Invoice, invoice_id, "Invoice")
    if inv.payments:
        raise HTTPException(409, "Invoices with payments can't be voided")
    if inv.status == "void":
        raise HTTPException(409, "Invoice is already void")
    for line in inv.lines:  # return tracked stock
        if line.item_id:
            item = t.db.get(Item, line.item_id)
            if item and item.stock is not None:
                item.stock += line.quantity
    inv.status = "void"
    t.log(f"Voided invoice {inv.number}")
    t.db.commit()
    return to_out(inv)


@router.get("/{invoice_id}/print", response_class=HTMLResponse)
def printable(invoice_id: int, t: Tenant = Depends(tenant)):
    """A clean printable invoice page (use the browser's Print → Save as PDF)."""
    from html import escape
    inv = get_owned(t, Invoice, invoice_id, "Invoice")
    o, tot, cur = t.org, totals(inv), t.org.currency

    def money(c: int) -> str:
        return f"{cur} {c / 100:,.2f}"

    rows = "".join(
        f"<tr><td>{escape(l.description)}</td><td class=r>{l.quantity}</td>"
        f"<td class=r>{money(l.unit_price_cents)}</td><td class=r>{money(l.quantity * l.unit_price_cents)}</td></tr>"
        for l in inv.lines
    )
    c = inv.customer
    return f"""<!DOCTYPE html><html><head><meta charset=utf-8><title>{escape(inv.number)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:760px;margin:40px auto;color:#1f2937}}
table{{width:100%;border-collapse:collapse;margin-top:24px}}td,th{{padding:8px;border-bottom:1px solid #e5e7eb;text-align:left}}
.r{{text-align:right}}h1{{margin:0}}.muted{{color:#6b7280}}.tot td{{border:none}}</style></head><body>
<div style="display:flex;justify-content:space-between"><div><h1>{escape(o.name)}</h1></div>
<div class=r><h2 style="margin:0">INVOICE</h2><div>{escape(inv.number)}</div>
<div class=muted>Issued {inv.issue_date} · Due {inv.due_date}</div><div><b>{display_status(inv).upper()}</b></div></div></div>
<p><b>Bill to</b><br>{escape(c.name)}<br>{escape(c.company)}<br>{escape(c.email)}<br>{escape(c.address)}</p>
<table><tr><th>Description</th><th class=r>Qty</th><th class=r>Unit</th><th class=r>Amount</th></tr>{rows}
<tr class=tot><td colspan=3 class=r>Subtotal</td><td class=r>{money(tot['subtotal_cents'])}</td></tr>
<tr class=tot><td colspan=3 class=r>Tax ({float(inv.tax_rate):g}%)</td><td class=r>{money(tot['tax_cents'])}</td></tr>
<tr class=tot><td colspan=3 class=r><b>Total</b></td><td class=r><b>{money(tot['total_cents'])}</b></td></tr>
<tr class=tot><td colspan=3 class=r>Paid</td><td class=r>{money(tot['paid_cents'])}</td></tr>
<tr class=tot><td colspan=3 class=r><b>Balance due</b></td><td class=r><b>{money(tot['balance_cents'])}</b></td></tr></table>
<p class=muted>{escape(inv.notes)}</p></body></html>"""
