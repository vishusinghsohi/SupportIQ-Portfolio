from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_roles, user_roles
from app.core.config import settings
from app.core.security import hash_password
from app.db import get_db, set_scope
from app.models import Agent, AuditLog, User
from app.models.accounts import AuthSession, LEGACY_ORG_ID, Membership, Organization
from app.schemas import LoginRequest, TokenResponse, UserResponse
from app.services import accounts, self_service
from app.services.time_service import utc_now

router = APIRouter(prefix="/api", tags=["accounts"])
CleanName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
Password = Annotated[str, StringConstraints(min_length=14, max_length=200)]
ActionToken = Annotated[str, StringConstraints(min_length=32, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Email(Payload):
    email: EmailStr


class Registration(Email):
    name: CleanName
    organization: CleanName


class Verification(Payload):
    token: ActionToken
    password: Password


class Invitation(Email):
    role: Literal["customer", "support_agent", "support_manager", "administrator"]


class InvitationAcceptance(Verification):
    name: CleanName


class WorkspaceChoice(Payload):
    organization_id: int


class PortfolioView(Payload):
    view: Literal["customer", "agent"]


class OrganizationCreate(Payload):
    name: CleanName


class DeleteAccount(Payload):
    password: Annotated[str, StringConstraints(min_length=8, max_length=200)]


def _origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if settings.environment == "production" and origin and origin != settings.public_origin:
        raise HTTPException(status_code=403, detail="Request origin is not allowed")


def _by_email(db: Session, email: str, *, lock: bool = False) -> User | None:
    query = select(User).where(User.email == email)
    return db.scalar(query.with_for_update() if lock else query)


def profile(db: Session, user: User) -> UserResponse:
    org_id = db.info.get("organization_id")
    organization = db.get(Organization, org_id) if org_id else None
    roles = user_roles(db, user.id)
    portfolio = bool(db.info.get("portfolio_workspace"))
    return UserResponse(id=user.id, email=user.email, full_name=user.full_name,
                        roles=roles, organization_id=org_id, organization_name=organization.name if organization else None,
                        portfolio_workspace=portfolio, customer_email=self_service.fictional_email(user.id) if portfolio else None)


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> TokenResponse:
    _origin(request)
    user = _by_email(db, str(payload.email).lower(), lock=True)
    if user is None or not accounts.matches_password(user, payload.password):
        # Use the same password derivation for unknown addresses.
        if user is None:
            accounts.matches_password(None, payload.password)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    eligible = accounts.memberships(db, user.id)
    if eligible:
        membership, organization = eligible[0]
        organization_id, roles = organization.id, [membership.role]
    elif settings.environment != "production":
        organization_id = LEGACY_ORG_ID
        roles = user_roles(db, user.id, organization_id)
    else:
        raise HTTPException(status_code=403, detail="No active workspace membership")
    if not roles:
        raise HTTPException(status_code=403, detail="No active workspace membership")
    set_scope(db, organization_id)
    db.info["portfolio_workspace"] = (
        settings.portfolio_self_service and roles == ["support_agent"]
        and self_service.has_portfolio_workspace(db, organization_id)
    )
    token = accounts.sign_in(db, response, user, organization_id, roles)
    return TokenResponse(access_token=token, expires_in_minutes=settings.jwt_expiry_minutes, user=profile(db, user))


@router.get("/auth/me", response_model=UserResponse)
def auth_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> UserResponse:
    return profile(db, user)


@router.get("/auth/options")
def auth_options():
    ready = not settings.portfolio_self_service or settings.account_email_ready
    return {"registration": settings.registration_enabled and ready, "password_recovery": ready}


@router.post("/auth/portfolio-view", response_model=TokenResponse)
def switch_portfolio_view(payload: PortfolioView, request: Request, response: Response,
                          user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not db.info.get("portfolio_workspace"):
        raise HTTPException(status_code=403, detail="This account has no portfolio workspace view")
    current = db.get(AuthSession, request.state.session_id, with_for_update=True, populate_existing=True)
    if current is None or current.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Session has expired")
    current.revoked_at = utc_now()
    customer = payload.view == "customer"
    roles = ["customer" if customer else "support_agent"]
    db.info["portfolio_customer_id"] = user.id if customer else None
    token = accounts.sign_in(db, response, user, current.organization_id, roles, customer_view=customer,
                             expires_at=current.expires_at)
    return TokenResponse(access_token=token, expires_in_minutes=settings.jwt_expiry_minutes, user=profile(db, user))


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    session_id = getattr(request.state, "session_id", None)
    session = db.get(AuthSession, session_id) if session_id else None
    if session and session.user_id == user.id:
        session.revoked_at = utc_now()
        db.commit()
    response.delete_cookie(accounts.SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")


@router.post("/auth/register", status_code=202)
def register(payload: Registration, request: Request, db: Session = Depends(get_db)):
    if not auth_options()["registration"]:
        raise HTTPException(status_code=403, detail="Registration is closed for this deployment")
    _origin(request)
    email = str(payload.email).lower()
    accounts.lock_email(db, email)
    if _by_email(db, email) is None:
        accounts.email_action(db, email, "register", {"organization": payload.organization, "name": payload.name,
                                                      "portfolio": settings.portfolio_self_service})
    return accounts.GENERIC_EMAIL_RESULT


@router.post("/auth/verify-email", status_code=204)
def verify(payload: Verification, request: Request, db: Session = Depends(get_db)):
    if not auth_options()["registration"]:
        raise HTTPException(status_code=403, detail="Registration is closed for this deployment")
    _origin(request)
    action = accounts.take_action(db, payload.token, "register")
    portfolio = settings.portfolio_self_service
    if portfolio != bool(action.info.get("portfolio")):
        raise HTTPException(status_code=400, detail="Invalid or expired link")
    if _by_email(db, action.email):
        raise HTTPException(status_code=409, detail="Account already exists")
    if portfolio:
        self_service.require_workspace_capacity(db)
    user = accounts.create_user(db, action.email, action.info["name"], payload.password)
    accounts.create_workspace(db, action.info["organization"], user.id, portfolio=portfolio)
    if portfolio:
        self_service.seed_workspace(db, user)
    db.commit()


@router.post("/auth/password-reset", status_code=202)
def request_reset(payload: Email, request: Request, db: Session = Depends(get_db)):
    _origin(request)
    if not auth_options()["password_recovery"]:
        return accounts.GENERIC_EMAIL_RESULT
    email = str(payload.email).lower()
    user = _by_email(db, email)
    if user and user.is_active and accounts.memberships(db, user.id):
        accounts.email_action(db, email, "reset")
    return accounts.GENERIC_EMAIL_RESULT


@router.post("/auth/password-reset/confirm", status_code=204)
def confirm_reset(payload: Verification, request: Request, db: Session = Depends(get_db)):
    _origin(request)
    if not auth_options()["password_recovery"]:
        raise HTTPException(status_code=503, detail="Password recovery is temporarily unavailable")
    action = accounts.take_action(db, payload.token, "reset")
    user = _by_email(db, action.email, lock=True)
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail="Invalid or expired link")
    user.password_hash = hash_password(payload.password)
    accounts.revoke_sessions(db, user.id)
    db.commit()


@router.delete("/auth/account", status_code=204)
def delete_account(payload: DeleteAccount, response: Response, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    if db.info["organization_id"] == LEGACY_ORG_ID or not accounts.matches_password(user, payload.password):
        raise HTTPException(status_code=403, detail="Account deletion requires a confirmed workspace user")
    accounts.erase_account(db, user)
    db.commit()
    response.delete_cookie(accounts.SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")


@router.get("/organizations")
def organizations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    eligible = accounts.memberships(db, user.id)
    return [{"id": organization.id, "name": organization.name, "role": membership.role,
             "active": organization.id == db.info["organization_id"]} for membership, organization in eligible]


@router.get("/workspaces")
def workspaces(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.models.accounts import Workspace
    rows = db.scalars(select(Workspace).where(Workspace.organization_id == db.info["organization_id"]))
    return [{"id": row.id, "slug": row.slug, "name": row.name} for row in rows]


@router.post("/organizations", status_code=201)
def add_organization(payload: OrganizationCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if settings.portfolio_self_service:
        raise HTTPException(status_code=403, detail="Portfolio accounts have one fictional workspace")
    if db.info["organization_id"] == LEGACY_ORG_ID:
        raise HTTPException(status_code=403, detail="Verify a beta account first")
    # Use a separate transaction so its ORM identity map has no objects from the previous workspace.
    with Session(db.get_bind()) as creation:
        organization = accounts.create_workspace(creation, payload.name, user.id)
        result = {"id": organization.id, "name": organization.name}
        creation.commit()
    return result


@router.post("/organizations/select", response_model=TokenResponse)
def select_workspace(payload: WorkspaceChoice, request: Request, response: Response,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if db.info.get("portfolio_workspace"):
        raise HTTPException(status_code=403, detail="Use the portfolio view switch")
    eligible = {org.id: (member, org) for member, org in accounts.memberships(db, user.id)}
    if payload.organization_id not in eligible:
        raise HTTPException(status_code=403, detail="Workspace membership required")
    member, organization = eligible[payload.organization_id]
    current = db.get(AuthSession, getattr(request.state, "session_id", ""), with_for_update=True, populate_existing=True)
    if current is None or current.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Session has expired")
    current.revoked_at = utc_now()
    token = accounts.sign_in(db, response, user, organization.id, [member.role])
    identity = UserResponse(id=user.id, email=user.email, full_name=user.full_name, roles=[member.role],
                            organization_id=organization.id, organization_name=organization.name)
    return TokenResponse(access_token=token, expires_in_minutes=settings.jwt_expiry_minutes, user=identity)


@router.get("/organizations/members")
def list_members(user: User = Depends(require_roles("administrator")), db: Session = Depends(get_db)):
    rows = db.execute(select(Membership, User).join(User, Membership.user_id == User.id)
                      .where(Membership.organization_id == db.info["organization_id"], User.is_active.is_(True)))
    return [{"id": member.id, "name": member.full_name, "email": member.email, "role": membership.role}
            for membership, member in rows]


@router.delete("/organizations/members/{member_id}", status_code=204)
def remove_member(member_id: int, user: User = Depends(require_roles("administrator")), db: Session = Depends(get_db)):
    org = db.info["organization_id"]
    if org == LEGACY_ORG_ID or member_id == user.id:
        raise HTTPException(status_code=409, detail="Use a different administrator to revoke this workspace access")
    db.get(Organization, org, with_for_update=True)
    target = db.get(Membership, (member_id, org), with_for_update=True)
    if target is None:
        raise HTTPException(status_code=404, detail="Member not found")
    db.delete(target)
    db.execute(update(AuthSession).where(AuthSession.organization_id == org, AuthSession.user_id == member_id,
                                        AuthSession.revoked_at.is_(None)).values(revoked_at=utc_now()))
    agent = db.scalar(select(Agent).where(Agent.user_id == member_id))
    if agent:
        agent.is_available = False
    db.add(AuditLog(actor_user_id=user.id, actor=user.full_name, action="Workspace access revoked",
                    details=f"Member ID={member_id}", created_at=utc_now()))
    db.commit()


@router.post("/organizations/invitations", status_code=202)
def invite(payload: Invitation, user: User = Depends(require_roles("administrator")), db: Session = Depends(get_db)):
    organization_id = db.info["organization_id"]
    if organization_id == LEGACY_ORG_ID:
        raise HTTPException(status_code=403, detail="Invitations require a beta workspace")
    email = str(payload.email).lower()
    existing = _by_email(db, email)
    if existing and db.get(Membership, (existing.id, organization_id)):
        raise HTTPException(status_code=409, detail="User is already a workspace member")
    db.add(AuditLog(actor_user_id=user.id, actor=user.full_name, action="Workspace invitation issued",
                    details=f"Role={payload.role}", created_at=utc_now()))
    accounts.email_action(db, email, "invite", {"organization_id": organization_id, "role": payload.role})
    return {"message": "Invitation issued."}


@router.post("/auth/invitations/accept", status_code=204)
def accept_invite(payload: InvitationAcceptance, request: Request, db: Session = Depends(get_db)):
    _origin(request)
    action = accounts.take_action(db, payload.token, "invite")
    organization = db.get(Organization, action.info["organization_id"], with_for_update=True)
    if organization is None or organization.legacy:
        raise HTTPException(status_code=400, detail="Invalid workspace invitation")
    user = _by_email(db, action.email)
    if user is None:
        user = accounts.create_user(db, action.email, payload.name, payload.password)
    elif not accounts.matches_password(user, payload.password):
        raise HTTPException(status_code=403, detail="Enter your existing account password")
    set_scope(db, organization.id)
    if not db.get(Membership, (user.id, organization.id)):
        db.add(Membership(user_id=user.id, organization_id=organization.id, role=action.info["role"]))
        accounts.make_agent(db, user.id, action.info["role"])
    db.add(AuditLog(actor_user_id=user.id, actor=user.full_name, action="Workspace invitation accepted",
                    details="Email invitation verified", created_at=utc_now()))
    db.commit()
