from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..deps import current_user, get_db
from ..models import ActivityLog, Membership, Organization, User
from ..schemas import LoginIn, SignupIn, TokenOut, UserOut
from ..security import create_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _token(request: Request, user: User) -> TokenOut:
    s = request.app.state.settings
    return TokenOut(access_token=create_token(user.id, s.secret_key, s.token_ttl_minutes))


@router.post("/signup", response_model=TokenOut, status_code=201)
def signup(body: SignupIn, request: Request, db: Session = Depends(get_db)):
    """Create an account and the first business workspace (the caller becomes its owner)."""
    if not request.app.state.settings.allow_signup:
        raise HTTPException(403, "Sign-ups are disabled on this server")
    email = body.email.lower()
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
    org = Organization(name=body.business_name.strip(), industry=body.industry, currency=body.currency.upper())
    db.add_all([user, org])
    db.flush()
    db.add(Membership(user_id=user.id, organization_id=org.id, role="owner"))
    db.add(ActivityLog(organization_id=org.id, user_id=user.id, action="Created the workspace"))
    db.commit()
    return _token(request, user)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return _token(request, user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user
