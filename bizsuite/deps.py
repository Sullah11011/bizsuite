"""Request dependencies: database session, current user, and tenant access control."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ActivityLog, Membership, Organization, User
from .security import decode_token

bearer = HTTPBearer(auto_error=False)
ROLE_RANK = {"member": 0, "admin": 1, "owner": 2}


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


def current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(401, "Not signed in", headers={"WWW-Authenticate": "Bearer"})
    user_id = decode_token(creds.credentials, request.app.state.settings.secret_key)
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(401, "Session expired — please sign in again", headers={"WWW-Authenticate": "Bearer"})
    return user


@dataclass
class Tenant:
    """The workspace a request acts in, plus the caller's role in it."""
    org: Organization
    user: User
    role: str
    db: Session

    def require(self, role: str) -> None:
        if ROLE_RANK[self.role] < ROLE_RANK[role]:
            raise HTTPException(403, f"This action needs the {role} role")

    def log(self, action: str) -> None:
        self.db.add(ActivityLog(organization_id=self.org.id, user_id=self.user.id, action=action[:255]))


def tenant(org_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Tenant:
    membership = db.scalar(
        select(Membership).where(Membership.organization_id == org_id, Membership.user_id == user.id)
    )
    if membership is None:
        # 404 (not 403) so workspace ids can't be probed
        raise HTTPException(404, "Workspace not found")
    return Tenant(org=membership.organization, user=user, role=membership.role, db=db)


def get_owned(t: Tenant, model, obj_id: int, label: str):
    """Fetch a row by id, but only if it belongs to the caller's workspace."""
    obj = t.db.get(model, obj_id)
    if obj is None or obj.organization_id != t.org.id:
        raise HTTPException(404, f"{label} not found")
    return obj
