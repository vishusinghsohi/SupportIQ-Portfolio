"""Issue or revoke private, fictional recruiter invitations from an operator shell."""

from argparse import ArgumentParser
from datetime import timedelta
from hashlib import sha256
import re
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import SessionLocal, set_scope
from app.models import Agent, KnowledgeBaseDocument, User
from app.models.accounts import EmailAction, Membership, Organization
from app.repositories.audit_repository import AuditRepository
from app.schemas import TicketCreate
from app.services.accounts import EMAIL_VALIDITY, create_user, create_workspace, revoke_sessions
from app.services.semantic_search import index_documents
from app.services.ticket_service import create_ticket
from app.services.time_service import utc_now


PREFIX = "Portfolio review "
REVIEW_ROLES = (("staff", "support_manager"), ("customer", "customer"))


def address(grant: str, role: str) -> str:
    return f"supportiq-{grant}-{role}@example.com"


def issue(db: Session) -> tuple[str, list[tuple[str, str, str]]]:
    grant = secrets.token_hex(8)
    owner = create_user(db, address(grant, "owner"), "Dormant portfolio owner", secrets.token_urlsafe(48))
    workspace = create_workspace(db, PREFIX + grant, owner.id)
    owner.is_active = False
    db.flush()
    owner_assignment = db.scalar(select(Agent).where(Agent.user_id == owner.id))
    if owner_assignment:
        owner_assignment.is_available = False

    now = utc_now()
    article = KnowledgeBaseDocument(
        public_id="KB-PORTFOLIO-BILLING", title="Duplicate subscription invoice", category="Billing",
        content="For duplicate billing or annual subscription charges, verify both invoice numbers against the "
                "fictional billing ledger. Send the details to Billing and Finance for review. Never request card details.",
        fictional_demo=False, updated_at=now,
    )
    db.add(article)
    create_ticket(db, TicketCreate(
        subject="Duplicate billing on the annual subscription",
        description="Our fictional business received two annual subscription invoices. Please review the duplicate charge.",
        customer_name="Portfolio customer", customer_email=address(grant, "customer"),
    ))
    db.flush()
    if settings.semantic_search:
        index_documents(db, article.id)

    links = []
    for alias, role in REVIEW_ROLES:
        token = secrets.token_urlsafe(32)
        email = address(grant, alias)
        db.add(EmailAction(
            digest=sha256(token.encode()).hexdigest(), email=email, purpose="invite",
            info={"organization_id": workspace.id, "role": role, "portfolio_grant": grant},
            expires_at=now + timedelta(minutes=EMAIL_VALIDITY["invite"]),
        ))
        links.append((alias, email, f"{settings.public_origin}/account#invite={token}"))
    AuditRepository().add(db, ticket=None, action="Portfolio invitations issued", actor="Portfolio operator",
                          details="Fictional workspace with support manager and customer invitations.")
    return grant, links


def revoke(db: Session, grant: str) -> None:
    workspace = db.scalar(select(Organization).where(Organization.name == PREFIX + grant,
                                                      Organization.legacy.is_(False)))
    if workspace is None:
        raise ValueError("Portfolio grant not found")
    emails = [address(grant, alias) for alias, _ in REVIEW_ROLES]
    actions = list(db.scalars(select(EmailAction).where(EmailAction.email.in_(emails),
                                                       EmailAction.purpose == "invite").with_for_update()))
    issued = [item for item in actions if item.info.get("portfolio_grant") == grant
              and item.info.get("organization_id") == workspace.id]
    if len(issued) != len(REVIEW_ROLES):
        raise ValueError("Expected both portfolio invitations")
    now = utc_now()
    for action in issued:
        action.used_at = action.used_at or now
    set_scope(db, workspace.id)
    for user in db.scalars(select(User).where(User.email.in_(emails)).with_for_update()):
        membership = db.get(Membership, (user.id, workspace.id))
        if membership and membership.role in {role for _, role in REVIEW_ROLES}:
            user.is_active = False
            revoke_sessions(db, user.id)
    AuditRepository().add(db, ticket=None, action="Portfolio access revoked", actor="Portfolio operator",
                          details="Review invitations and matching fictional participant sessions closed.")


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("issue")
    close = commands.add_parser("revoke")
    close.add_argument("grant")
    args = parser.parse_args()
    if settings.environment != "production" or settings.registration_enabled:
        parser.error("Use the production portfolio configuration with public registration disabled")
    if args.action == "revoke" and not re.fullmatch(r"[a-f0-9]{16}", args.grant):
        parser.error("Invalid portfolio grant ID")

    with SessionLocal.begin() as db:
        if args.action == "revoke":
            revoke(db, args.grant)
            return
        grant, links = issue(db)
    # This output is private and is intended for a root-only operator file.
    print(f"Grant {grant}. Each link is single use and expires after 24 hours.")
    for alias, email, link in links:
        print(f"{alias} login: {email}\n{alias} invitation: {link}")


if __name__ == "__main__":
    main()
