from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import plans
from ..deps import Tenant, current_user, get_db, tenant
from ..models import ActivityLog, Membership, Organization, User
from ..schemas import MemberIn, MemberOut, OrgIn, OrgOut, OrgUpdate, PlanChange

router = APIRouter(prefix="/api/orgs", tags=["workspaces"])


def _org_out(org: Organization, role: str | None) -> OrgOut:
    out = OrgOut.model_validate(org)
    out.tax_rate = float(org.tax_rate)
    out.role = role
    return out


@router.get("", response_model=list[OrgOut])
def my_workspaces(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Organization, Membership.role)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Organization.name)
    ).all()
    return [_org_out(o, r) for o, r in rows]


@router.post("", response_model=OrgOut, status_code=201)
def create_workspace(body: OrgIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org = Organization(**body.model_dump())
    db.add(org)
    db.flush()
    db.add(Membership(user_id=user.id, organization_id=org.id, role="owner"))
    db.add(ActivityLog(organization_id=org.id, user_id=user.id, action="Created the workspace"))
    db.commit()
    return _org_out(org, "owner")


@router.get("/{org_id}", response_model=OrgOut)
def get_workspace(t: Tenant = Depends(tenant)):
    return _org_out(t.org, t.role)


@router.patch("/{org_id}", response_model=OrgOut)
def update_workspace(body: OrgUpdate, t: Tenant = Depends(tenant)):
    t.require("admin")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(t.org, field, value.upper() if field == "currency" else value)
    t.log("Updated workspace settings")
    t.db.commit()
    return _org_out(t.org, t.role)


# ---------- members ----------
@router.get("/{org_id}/members", response_model=list[MemberOut])
def list_members(t: Tenant = Depends(tenant)):
    rows = t.db.execute(
        select(User, Membership.role).join(Membership).where(Membership.organization_id == t.org.id).order_by(User.name)
    ).all()
    return [MemberOut(user_id=u.id, name=u.name, email=u.email, role=r) for u, r in rows]


@router.post("/{org_id}/members", response_model=MemberOut, status_code=201)
def add_member(body: MemberIn, t: Tenant = Depends(tenant)):
    """Add an existing BizSuite user to this workspace by email."""
    t.require("admin")
    if body.role == "owner":
        t.require("owner")
    user = t.db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is None:
        raise HTTPException(404, "No account with that email. Ask them to sign up first.")
    exists = t.db.scalar(
        select(Membership).where(Membership.organization_id == t.org.id, Membership.user_id == user.id)
    )
    if exists:
        raise HTTPException(409, "They are already a member")
    plans.enforce(t.db, t.org, "members")
    t.db.add(Membership(user_id=user.id, organization_id=t.org.id, role=body.role))
    t.log(f"Added {user.email} as {body.role}")
    t.db.commit()
    return MemberOut(user_id=user.id, name=user.name, email=user.email, role=body.role)


def _membership(t: Tenant, user_id: int) -> Membership:
    m = t.db.scalar(select(Membership).where(Membership.organization_id == t.org.id, Membership.user_id == user_id))
    if m is None:
        raise HTTPException(404, "Member not found")
    return m


def _owner_count(t: Tenant) -> int:
    return t.db.scalar(
        select(func.count()).select_from(Membership).where(
            Membership.organization_id == t.org.id, Membership.role == "owner"
        )
    )


@router.patch("/{org_id}/members/{user_id}", response_model=MemberOut)
def change_role(user_id: int, body: MemberIn, t: Tenant = Depends(tenant)):
    t.require("owner")
    m = _membership(t, user_id)
    if m.role == "owner" and body.role != "owner" and _owner_count(t) == 1:
        raise HTTPException(400, "A workspace needs at least one owner")
    m.role = body.role
    t.log(f"Changed {m.user.email} to {body.role}")
    t.db.commit()
    return MemberOut(user_id=m.user.id, name=m.user.name, email=m.user.email, role=m.role)


@router.delete("/{org_id}/members/{user_id}", status_code=204)
def remove_member(user_id: int, t: Tenant = Depends(tenant)):
    m = _membership(t, user_id)
    if user_id != t.user.id:  # anyone may leave; removing others needs admin
        t.require("admin")
        if m.role == "owner":
            t.require("owner")
    if m.role == "owner" and _owner_count(t) == 1:
        raise HTTPException(400, "A workspace needs at least one owner")
    t.log(f"Removed {m.user.email}")
    t.db.delete(m)
    t.db.commit()


# ---------- plan & usage ----------
@router.get("/{org_id}/plan")
def plan_and_usage(t: Tenant = Depends(tenant)):
    return {"plan": t.org.plan, "limits": plans.PLANS[t.org.plan], "usage": plans.usage(t.db, t.org), "plans": plans.PLANS}


@router.post("/{org_id}/plan")
def change_plan(body: PlanChange, t: Tenant = Depends(tenant)):
    """Switch plan. Hook your payment provider (e.g. Stripe Checkout) in here before going live."""
    t.require("owner")
    t.org.plan = body.plan
    t.log(f"Switched to the {plans.PLANS[body.plan]['label']} plan")
    t.db.commit()
    return {"plan": t.org.plan}


@router.get("/{org_id}/activity")
def activity(t: Tenant = Depends(tenant), limit: int = 50):
    rows = t.db.execute(
        select(ActivityLog, User.name)
        .outerjoin(User, User.id == ActivityLog.user_id)
        .where(ActivityLog.organization_id == t.org.id)
        .order_by(ActivityLog.id.desc())
        .limit(min(limit, 200))
    ).all()
    return [{"at": a.created_at, "who": n, "action": a.action} for a, n in rows]
