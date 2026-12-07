"""Tenant memberships, revocable sessions and purpose-bound email actions."""

from __future__ import annotations

import hashlib
import logging
import secrets
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from uuid import uuid4

import httpx
from fastapi import HTTPException, Response
from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import consume_bucket
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Agent, Department, User
from app.models.accounts import AuthSession, EmailAction, Membership, Organization, Workspace
from app.services.seed import seed_reference_data
from app.services.time_service import ensure_utc, utc_now

SESSION_COOKIE = "__Host-supportiq"
EMAIL_VALIDITY = {"register": 30, "reset": 20, "invite": 1440}
GENERIC_EMAIL_RESULT = {"message": "If eligible, the address will receive an email with the next step."}

# Equalize the costly part of login for missing and existing accounts.
DUMMY_HASH = hash_password(secrets.token_urlsafe(32))


def matches_password(user: User | None, password: str) -> bool:
    valid = verify_password(password, user.password_hash if user else DUMMY_HASH)
    return bool(valid and user and user.is_active)


def memberships(db: Session, user_id: int) -> list[tuple[Membership, Organization]]:
    query = select(Membership, Organization).join(Organization).where(Membership.user_id == user_id)
    if settings.environment == "production":
        query = query.where(Organization.legacy.is_(False))
    return list(db.execute(query.order_by(Organization.id)))


def session_for(db: Session, session_id: str, user_id: int) -> AuthSession | None:
    session = db.get(AuthSession, session_id)
    if (session is None or session.user_id != user_id or session.revoked_at
        or ensure_utc(session.expires_at) <= utc_now()):
        return None
    return session


def sign_in(db: Session, response: Response, user: User, organization_id: int, roles: list[str], *,
            customer_view: bool = False, expires_at=None) -> str | None:
    session_id = str(uuid4())
    db.add(AuthSession(id=session_id, user_id=user.id, organization_id=organization_id,
                       expires_at=expires_at or utc_now() + timedelta(minutes=settings.jwt_expiry_minutes)))
    db.commit()
    token = create_access_token(user.id, user.email, roles, session_id, customer_view=customer_view)
    if settings.environment == "production":
        response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=True, samesite="strict", path="/",
                            max_age=settings.jwt_expiry_minutes * 60)
        return None
    return token


def revoke_sessions(db: Session, user_id: int) -> None:
    db.execute(update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
               .values(revoked_at=utc_now()))


def lock_email(db: Session, email: str) -> None:
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:email, 70934))"), {"email": email})


def _send_email(email: str, purpose: str, token: str) -> None:
    if not (settings.smtp_sender and settings.public_origin):
        raise HTTPException(status_code=503, detail="Account email is temporarily unavailable")
    subject = {"register": "Verify your SupportIQ address", "reset": "Reset your SupportIQ password",
               "invite": "SupportIQ workspace invitation"}[purpose]
    instruction = {
        "register": "Follow the link to verify your email address and choose a password for your SupportIQ account.",
        "reset": "A password reset was requested for your SupportIQ account. Follow the link to choose a new password.",
        "invite": "You were invited to a SupportIQ workspace. Follow the link to review and accept the invitation.",
    }[purpose]
    # A fragment keeps the token out of reverse proxies and access logs.
    link = f"{settings.public_origin}/account#{purpose}={token}"
    validity = timedelta(minutes=EMAIL_VALIDITY[purpose])
    expiration = "24 hours" if validity == timedelta(days=1) else f"{EMAIL_VALIDITY[purpose]} minutes"
    body = (
        f"{instruction}\n\n{link}\n\n"
        f"This link can be used once and expires in {expiration}.\n"
        "If you did not expect this message, you can ignore it.\n\n"
        "SupportIQ"
    )
    send_service_email(email, subject, body)


def send_service_email(email: str, subject: str, body: str) -> None:
    if not settings.smtp_sender:
        raise HTTPException(status_code=503, detail="Account email is temporarily unavailable")
    if settings.email_provider == "brevo":
        _send_brevo(email, subject, body)
        return
    if settings.email_provider == "acs":
        _send_acs(email, subject, body)
        return
    message = EmailMessage()
    message["From"] = settings.smtp_sender
    message["To"] = email
    message["Subject"] = subject
    if not settings.smtp_host:
        raise HTTPException(status_code=503, detail="Account email is temporarily unavailable")
    message.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=8) as server:
            server.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise HTTPException(status_code=503, detail="Account email is temporarily unavailable") from exc


def _send_brevo(email: str, subject: str, body: str) -> None:
    if not settings.brevo_api_key:
        raise HTTPException(status_code=503, detail="Account email is temporarily unavailable")
    try:
        response = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": settings.brevo_api_key},
            json={"sender": {"email": settings.smtp_sender}, "to": [{"email": email}],
                  "subject": subject, "textContent": body},
            timeout=8, follow_redirects=False,
        )
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Account email is temporarily unavailable") from None
    if response.status_code != 201:
        raise HTTPException(status_code=503, detail="Account email is temporarily unavailable")


def _send_acs(email: str, subject: str, body: str) -> None:
    try:
        with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
            identity = client.get("http://169.254.169.254/metadata/identity/oauth2/token",
                                  headers={"Metadata": "true"},
                                  params={"api-version": "2018-02-01", "resource": "https://communication.azure.com/"})
            identity.raise_for_status()
            token = identity.json()["access_token"]
            if not isinstance(token, str) or not token:
                raise ValueError("Empty managed identity credential")
            response = client.post(f"{settings.acs_email_endpoint}/emails:send", params={"api-version": "2023-03-31"},
                                   headers={"Authorization": f"Bearer {token}"},
                                   json={"senderAddress": settings.smtp_sender, "recipients": {"to": [{"address": email}]},
                                         "content": {"subject": subject, "plainText": body},
                                         "userEngagementTrackingDisabled": True})
            if response.status_code == 202:
                return
            logging.getLogger(__name__).warning("Azure Email refused the request with status %s", response.status_code)
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        logging.getLogger(__name__).warning("Azure Email request failed (%s)", type(exc).__name__)
    raise HTTPException(status_code=503, detail="Account email is temporarily unavailable")


def email_action(db: Session, email: str, purpose: str, info: dict | None = None) -> None:
    lock_email(db, email)
    now = utc_now()
    # Distinct invitations for different organizations can coexist. All other
    # actions for the same address/purpose are replaced when re-issued.
    prior = select(EmailAction).where(EmailAction.email == email, EmailAction.purpose == purpose,
                                      EmailAction.used_at.is_(None), EmailAction.expires_at > now)
    existing = list(db.scalars(prior))
    if settings.portfolio_self_service and purpose in {"register", "reset"}:
        from app.services.self_service import pending_capacity

        if not settings.account_email_ready or any(
            ensure_utc(action.expires_at) > now + timedelta(minutes=EMAIL_VALIDITY[purpose] - 10)
            for action in existing
        ):
            return
        if purpose == "register" and not existing and not pending_capacity(db):
            return
        if consume_bucket(db, "portfolio", "mail-hour", 8, 3600) or consume_bucket(db, "portfolio", "mail-minute", 4):
            return
    token = secrets.token_urlsafe(32)
    try:
        with db.begin_nested():
            for action in existing:
                if purpose != "invite" or action.info.get("organization_id") == (info or {}).get("organization_id"):
                    action.used_at = now
            db.add(EmailAction(digest=hashlib.sha256(token.encode()).hexdigest(), email=email, purpose=purpose,
                               info=info or {}, expires_at=now + timedelta(minutes=EMAIL_VALIDITY[purpose])))
            db.flush()
            _send_email(email, purpose, token)
    except HTTPException:
        if not settings.portfolio_self_service or purpose == "invite":
            raise
    db.commit()


def take_action(db: Session, token: str, purpose: str) -> EmailAction:
    digest = hashlib.sha256(token.encode()).hexdigest()
    candidate = db.get(EmailAction, digest)
    if candidate is None:
        raise HTTPException(status_code=400, detail="Invalid or expired link")
    lock_email(db, candidate.email)
    action = db.scalar(select(EmailAction).where(EmailAction.digest == digest).with_for_update()
                       .execution_options(populate_existing=True))
    if action is None or action.purpose != purpose or action.used_at or ensure_utc(action.expires_at) <= utc_now():
        raise HTTPException(status_code=400, detail="Invalid or expired link")
    action.used_at = utc_now()
    return action


def create_user(db: Session, email: str, full_name: str, password: str) -> User:
    user = User(email=email, full_name=full_name, password_hash=hash_password(password),
                is_active=True, created_at=utc_now())
    db.add(user)
    db.flush()
    return user


def create_workspace(db: Session, name: str, user_id: int, *, portfolio: bool = False) -> Organization:
    organization = Organization(name=name, legacy=False, created_at=utc_now())
    db.add(organization)
    db.flush()
    role = "support_agent" if portfolio else "administrator"
    db.add(Workspace(organization_id=organization.id, slug="portfolio" if portfolio else "default", name=name))
    db.add(Membership(user_id=user_id, organization_id=organization.id, role=role))
    seed_reference_data(db, organization_id=organization.id)
    make_agent(db, user_id, role)
    return organization


def make_agent(db: Session, user_id: int, role: str) -> None:
    if role == "customer":
        return
    existing = db.scalar(select(Agent).where(Agent.user_id == user_id))
    if existing:
        existing.is_available = True
        return
    department = db.scalar(select(Department.id).where(Department.name == "Technical Support"))
    if department is None:
        raise HTTPException(status_code=409, detail="Workspace setup is incomplete")
    db.add(Agent(user_id=user_id, department_id=department, is_available=True, created_at=utc_now()))


def erase_account(db: Session, user: User) -> None:
    lock_email(db, user.email)
    # Lock organization rows in a consistent order before counting administrators.
    owned = select(Membership.organization_id).where(Membership.user_id == user.id, Membership.role == "administrator")
    organizations = db.scalars(select(Organization).where(Organization.id.in_(owned)).order_by(Organization.id).with_for_update())
    for organization in organizations:
        replacement = db.scalar(select(Membership.user_id).where(Membership.organization_id == organization.id,
                                Membership.role == "administrator", Membership.user_id != user.id).limit(1))
        if replacement is None:
            raise HTTPException(status_code=409, detail="Add another administrator before deleting this account")
    revoke_sessions(db, user.id)
    db.execute(delete(Membership).where(Membership.user_id == user.id))
    db.execute(delete(EmailAction).where(EmailAction.email == user.email))
    user.is_active = False
    user.email = f"deleted-{uuid4()}@deleted.invalid"
    user.full_name = "Deleted user"
    user.password_hash = "disabled"
