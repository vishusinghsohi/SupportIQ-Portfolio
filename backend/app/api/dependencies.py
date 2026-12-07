from __future__ import annotations

from collections.abc import Callable

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decode_access_token
from app.db import get_db, set_scope
from app.models import Role, User, UserRole
from app.models.accounts import LEGACY_ORG_ID, Membership, Organization, ROLES
from app.services.accounts import SESSION_COOKIE, session_for
from app.services.self_service import has_portfolio_workspace

bearer = HTTPBearer(auto_error=False)


def user_roles(db: Session, user_id: int, organization_id: int | None = None) -> list[str]:
    scope = organization_id or db.info.get("organization_id")
    if scope == LEGACY_ORG_ID and settings.environment != "production":
        return list(db.scalars(
            select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)
        ))
    membership = db.get(Membership, (user_id, scope)) if scope is not None else None
    if membership and scope == db.info.get("organization_id") and db.info.get("portfolio_customer_id") == user_id:
        return ["customer"]
    return [membership.role] if membership else []


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    cookie = request.cookies.get(SESSION_COOKIE)
    token = credentials.credentials if credentials else cookie
    if not token and settings.environment in {"demo", "test"} and not settings.auth_enabled:
        user = db.scalar(select(User).where(User.email == "admin@supportiq-demo.com"))
        if user and user.is_active:
            set_scope(db, LEGACY_ORG_ID)
            return user
        raise HTTPException(status_code=503, detail="No demo user is available")
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    if cookie and not credentials and request.method not in {"GET", "HEAD", "OPTIONS"}:
        if request.headers.get("origin") != settings.public_origin:
            raise HTTPException(status_code=403, detail="Request origin is not allowed")
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, ValueError, TypeError, KeyError) as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired session") from exc

    session = session_for(db, payload["sid"], user_id)
    user = db.get(User, user_id)
    if not session or not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    organization = db.get(Organization, session.organization_id)
    if not organization or (settings.environment == "production" and organization.legacy):
        raise HTTPException(status_code=403, detail="Workspace unavailable")
    roles = user_roles(db, user.id, organization.id)
    if not set(roles).intersection(ROLES):
        raise HTTPException(status_code=403, detail="Workspace membership required")
    portfolio = (settings.portfolio_self_service and roles == ["support_agent"]
                 and has_portfolio_workspace(db, organization.id))
    if payload.get("portfolio_customer") is True:
        if not portfolio:
            raise HTTPException(status_code=403, detail="Portfolio customer view unavailable")
        db.info["portfolio_customer_id"] = user.id
    db.info["portfolio_workspace"] = portfolio
    request.state.session_id = session.id
    set_scope(db, organization.id)
    return user


def require_roles(*required_roles: str) -> Callable:
    def dependency(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        if not set(user_roles(db, user.id)).intersection(required_roles):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role permissions")
        return user

    return dependency
