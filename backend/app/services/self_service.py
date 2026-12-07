"""Bounded, fictional workspace provisioning on the existing tenant schema."""

from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AuditLog, KnowledgeBaseDocument, Ticket
from app.models.accounts import EmailAction, Organization, RequestBucket, Workspace
from app.schemas import TicketCreate
from app.services.semantic_search import index_documents
from app.services.ticket_service import create_ticket
from app.services.time_service import utc_now

WORKSPACE_SLUG = "portfolio"
WORKSPACE_LIMIT = 50
PENDING_LIMIT = 50
TICKET_LIMIT = 50


def has_portfolio_workspace(db: Session, organization_id: int) -> bool:
    return db.scalar(select(Workspace.id).where(Workspace.organization_id == organization_id,
                                                Workspace.slug == WORKSPACE_SLUG)) is not None


def fictional_email(user_id: int) -> str:
    return f"reviewer-{user_id}@example.com"


def customer_email(db: Session, user) -> str:
    return fictional_email(user.id) if db.info.get("portfolio_workspace") else user.email


def pending_capacity(db: Session) -> bool:
    db.execute(text("SELECT pg_advisory_xact_lock(7093501)"))
    pending = db.scalar(select(func.count()).select_from(EmailAction).where(
        EmailAction.purpose == "register", EmailAction.used_at.is_(None), EmailAction.expires_at > utc_now()))
    return pending < PENDING_LIMIT


def require_workspace_capacity(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(7093502)"))
    total = db.scalar(select(func.count()).select_from(Workspace).where(Workspace.slug == WORKSPACE_SLUG))
    if total >= WORKSPACE_LIMIT:
        raise HTTPException(status_code=429, detail="The portfolio workspace limit has been reached")


def require_ticket_capacity(db: Session) -> None:
    if db.info.get("portfolio_workspace"):
        org_id = db.info["organization_id"]
        db.get(Organization, org_id, with_for_update=True)
        total = db.scalar(select(func.count()).select_from(Ticket).where(Ticket.organization_id == org_id))
        if total >= TICKET_LIMIT:
            raise HTTPException(status_code=409, detail="This portfolio workspace has reached its ticket limit")


def seed_workspace(db: Session, user) -> None:
    """Give the reviewer an example ticket tied to a fictional customer address."""
    now = utc_now()
    article = KnowledgeBaseDocument(
        public_id="KB-PORTFOLIO-BILLING", title="Duplicate subscription invoice", category="Billing",
        content="For duplicate subscription charges, verify both invoice numbers against the fictional billing "
                "ledger. Send the details to Billing and Finance for review. Never request card details.",
        fictional_demo=False, updated_at=now,
    )
    db.add(article)
    db.flush()
    if settings.semantic_search:
        index_documents(db, article.id)
    create_ticket(db, TicketCreate(
        subject="Duplicate billing on the annual subscription",
        description="Our fictional business received two annual subscription invoices. Please review the duplicate charge.",
        customer_name="Portfolio customer", customer_email=fictional_email(user.id),
    ))
    db.add(AuditLog(actor_user_id=user.id, actor=user.full_name, action="Portfolio workspace created",
                   details="Email verified. Fictional workspace and support-agent membership created.", created_at=now))


def purge_expired_actions(db: Session) -> None:
    now = utc_now()
    db.execute(delete(EmailAction).where(EmailAction.expires_at <= now,
                                        EmailAction.purpose.in_(("register", "reset"))))
    # The minute buckets only need one past day. Mail uses a separate key for its hour window.
    db.execute(delete(RequestBucket).where(RequestBucket.window < int((now - timedelta(days=1)).timestamp()) // 60))
