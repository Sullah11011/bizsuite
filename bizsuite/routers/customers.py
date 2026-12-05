from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select

from .. import plans
from ..deps import Tenant, get_owned, tenant
from ..models import Customer, Invoice
from ..schemas import CustomerIn, CustomerOut

router = APIRouter(prefix="/api/orgs/{org_id}/customers", tags=["customers"])


@router.get("", response_model=list[CustomerOut])
def list_customers(t: Tenant = Depends(tenant), q: str = "", limit: int = 100, offset: int = 0):
    stmt = select(Customer).where(Customer.organization_id == t.org.id)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Customer.name.ilike(like), Customer.email.ilike(like),
                              Customer.company.ilike(like), Customer.phone.ilike(like)))
    return t.db.scalars(stmt.order_by(Customer.name).limit(min(limit, 500)).offset(offset)).all()


@router.post("", response_model=CustomerOut, status_code=201)
def create_customer(body: CustomerIn, t: Tenant = Depends(tenant)):
    plans.enforce(t.db, t.org, "customers")
    c = Customer(organization_id=t.org.id, **body.model_dump())
    t.db.add(c)
    t.log(f"Added customer {c.name}")
    t.db.commit()
    return c


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(customer_id: int, t: Tenant = Depends(tenant)):
    return get_owned(t, Customer, customer_id, "Customer")


@router.put("/{customer_id}", response_model=CustomerOut)
def update_customer(customer_id: int, body: CustomerIn, t: Tenant = Depends(tenant)):
    c = get_owned(t, Customer, customer_id, "Customer")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    t.db.commit()
    return c


@router.delete("/{customer_id}", status_code=204)
def delete_customer(customer_id: int, t: Tenant = Depends(tenant)):
    t.require("admin")
    c = get_owned(t, Customer, customer_id, "Customer")
    if t.db.scalar(select(Invoice.id).where(Invoice.customer_id == c.id).limit(1)):
        raise HTTPException(409, "This customer has invoices and can't be deleted")
    t.log(f"Deleted customer {c.name}")
    t.db.delete(c)
    t.db.commit()
