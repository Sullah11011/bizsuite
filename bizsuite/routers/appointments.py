from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from ..deps import Tenant, get_owned, tenant
from ..models import Appointment, Customer, Membership
from ..schemas import AppointmentIn, AppointmentOut, AppointmentStatus

router = APIRouter(prefix="/api/orgs/{org_id}/appointments", tags=["appointments"])


def _naive(dt: datetime) -> datetime:
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def _validate(t: Tenant, body: AppointmentIn, exclude_id: int | None = None) -> None:
    if body.customer_id is not None:
        get_owned(t, Customer, body.customer_id, "Customer")
    if body.staff_user_id is not None:
        member = t.db.scalar(select(Membership).where(
            Membership.organization_id == t.org.id, Membership.user_id == body.staff_user_id))
        if member is None:
            raise HTTPException(404, "Staff member not found in this workspace")
        clash = t.db.scalar(select(Appointment).where(
            Appointment.organization_id == t.org.id,
            Appointment.staff_user_id == body.staff_user_id,
            Appointment.status == "scheduled",
            Appointment.starts_at < _naive(body.ends_at),
            Appointment.ends_at > _naive(body.starts_at),
            Appointment.id != (exclude_id or 0),
        ))
        if clash:
            raise HTTPException(409, f"That staff member is already booked: {clash.title} "
                                     f"{clash.starts_at:%H:%M}–{clash.ends_at:%H:%M}")


@router.get("", response_model=list[AppointmentOut])
def list_appointments(t: Tenant = Depends(tenant), start: datetime | None = None, end: datetime | None = None,
                      staff_user_id: int | None = None):
    stmt = select(Appointment).where(Appointment.organization_id == t.org.id)
    if start:
        stmt = stmt.where(Appointment.ends_at > _naive(start))
    if end:
        stmt = stmt.where(Appointment.starts_at < _naive(end))
    if staff_user_id:
        stmt = stmt.where(Appointment.staff_user_id == staff_user_id)
    return t.db.scalars(stmt.order_by(Appointment.starts_at)).all()


@router.post("", response_model=AppointmentOut, status_code=201)
def create_appointment(body: AppointmentIn, t: Tenant = Depends(tenant)):
    _validate(t, body)
    data = body.model_dump()
    data["starts_at"], data["ends_at"] = _naive(body.starts_at), _naive(body.ends_at)
    appt = Appointment(organization_id=t.org.id, **data)
    t.db.add(appt)
    t.log(f"Booked {appt.title} on {appt.starts_at:%Y-%m-%d %H:%M}")
    t.db.commit()
    return appt


@router.put("/{appointment_id}", response_model=AppointmentOut)
def reschedule(appointment_id: int, body: AppointmentIn, t: Tenant = Depends(tenant)):
    appt = get_owned(t, Appointment, appointment_id, "Appointment")
    _validate(t, body, exclude_id=appt.id)
    for k, v in body.model_dump().items():
        setattr(appt, k, _naive(v) if isinstance(v, datetime) else v)
    t.db.commit()
    return appt


@router.post("/{appointment_id}/status", response_model=AppointmentOut)
def set_status(appointment_id: int, body: AppointmentStatus, t: Tenant = Depends(tenant)):
    appt = get_owned(t, Appointment, appointment_id, "Appointment")
    appt.status = body.status
    t.log(f"Marked {appt.title} as {body.status}")
    t.db.commit()
    return appt
