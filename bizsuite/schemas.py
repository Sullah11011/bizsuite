from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

Role = Literal["owner", "admin", "member"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- auth ----------
class SignupIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    business_name: str = Field(min_length=1, max_length=120)
    industry: str = Field(default="general", max_length=60)
    currency: str = Field(default="USD", min_length=3, max_length=3)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORM):
    id: int
    name: str
    email: str


# ---------- organizations ----------
class OrgIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    industry: str = Field(default="general", max_length=60)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    tax_rate: float = Field(default=0, ge=0, le=100)
    invoice_prefix: str = Field(default="INV", min_length=1, max_length=10)

    @field_validator("currency")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.upper()


class OrgUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    industry: str | None = Field(default=None, max_length=60)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    tax_rate: float | None = Field(default=None, ge=0, le=100)
    invoice_prefix: str | None = Field(default=None, min_length=1, max_length=10)


class OrgOut(ORM):
    id: int
    name: str
    industry: str
    currency: str
    tax_rate: float
    plan: str
    invoice_prefix: str
    role: Role | None = None


class MemberIn(BaseModel):
    email: EmailStr
    role: Role = "member"


class MemberOut(BaseModel):
    user_id: int
    name: str
    email: str
    role: Role


class PlanChange(BaseModel):
    plan: Literal["free", "pro", "business"]


# ---------- customers ----------
class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(default="", max_length=255)
    phone: str = Field(default="", max_length=40)
    company: str = Field(default="", max_length=120)
    address: str = ""
    notes: str = ""


class CustomerOut(ORM, CustomerIn):
    id: int
    created_at: datetime


# ---------- catalog ----------
class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["product", "service"] = "service"
    sku: str = Field(default="", max_length=60)
    price_cents: int = Field(ge=0)
    stock: int | None = Field(default=None, ge=0)
    description: str = ""
    active: bool = True


class ItemOut(ORM, ItemIn):
    id: int


# ---------- invoices ----------
class LineIn(BaseModel):
    item_id: int | None = None
    description: str = Field(default="", max_length=255)
    quantity: int = Field(default=1, ge=1, le=100_000)
    unit_price_cents: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def needs_something(self):
        if self.item_id is None and (not self.description or self.unit_price_cents is None):
            raise ValueError("A line needs either item_id, or a description and unit_price_cents")
        return self


class InvoiceIn(BaseModel):
    customer_id: int
    issue_date: date | None = None
    due_in_days: int = Field(default=14, ge=0, le=365)
    tax_rate: float | None = Field(default=None, ge=0, le=100)
    notes: str = ""
    lines: list[LineIn] = Field(min_length=1, max_length=200)


class LineOut(ORM):
    id: int
    item_id: int | None
    description: str
    quantity: int
    unit_price_cents: int


class PaymentIn(BaseModel):
    amount_cents: int = Field(gt=0)
    method: str = Field(default="cash", max_length=30)
    reference: str = Field(default="", max_length=120)
    paid_on: date | None = None


class PaymentOut(ORM):
    id: int
    amount_cents: int
    method: str
    reference: str
    paid_on: date


class InvoiceOut(BaseModel):
    id: int
    number: str
    status: str  # draft | sent | overdue | paid | void
    customer_id: int
    customer_name: str
    issue_date: date
    due_date: date
    tax_rate: float
    notes: str
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    paid_cents: int
    balance_cents: int
    lines: list[LineOut]
    payments: list[PaymentOut]


# ---------- appointments ----------
class AppointmentIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    starts_at: datetime
    ends_at: datetime
    customer_id: int | None = None
    staff_user_id: int | None = None
    notes: str = ""

    @model_validator(mode="after")
    def order(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class AppointmentStatus(BaseModel):
    status: Literal["scheduled", "completed", "cancelled", "no_show"]


class AppointmentOut(ORM):
    id: int
    title: str
    starts_at: datetime
    ends_at: datetime
    customer_id: int | None
    staff_user_id: int | None
    status: str
    notes: str
