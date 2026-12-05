from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select

from ..deps import Tenant, get_owned, tenant
from ..models import Item
from ..schemas import ItemIn, ItemOut

router = APIRouter(prefix="/api/orgs/{org_id}/items", tags=["catalog"])


@router.get("", response_model=list[ItemOut])
def list_items(t: Tenant = Depends(tenant), include_inactive: bool = False):
    stmt = select(Item).where(Item.organization_id == t.org.id)
    if not include_inactive:
        stmt = stmt.where(Item.active.is_(True))
    return t.db.scalars(stmt.order_by(Item.name)).all()


@router.post("", response_model=ItemOut, status_code=201)
def create_item(body: ItemIn, t: Tenant = Depends(tenant)):
    t.require("admin")
    item = Item(organization_id=t.org.id, **body.model_dump())
    t.db.add(item)
    t.log(f"Added {item.kind} {item.name}")
    t.db.commit()
    return item


@router.put("/{item_id}", response_model=ItemOut)
def update_item(item_id: int, body: ItemIn, t: Tenant = Depends(tenant)):
    t.require("admin")
    item = get_owned(t, Item, item_id, "Item")
    for k, v in body.model_dump().items():
        setattr(item, k, v)
    t.db.commit()
    return item


@router.delete("/{item_id}", status_code=204)
def archive_item(item_id: int, t: Tenant = Depends(tenant)):
    """Items are archived, not deleted, so old invoices keep their history."""
    t.require("admin")
    item = get_owned(t, Item, item_id, "Item")
    item.active = False
    t.log(f"Archived {item.name}")
    t.db.commit()
