"""Priority confirmation deadlines and an operator alert job for the production queue."""

from datetime import datetime, timedelta
import os

from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import SessionLocal, set_scope
from app.models import AuditLog, Ticket
from app.models.accounts import Organization
from app.repositories.audit_repository import AuditRepository
from app.services.accounts import send_service_email
from app.services.time_service import ensure_utc, utc_now


CRITICAL_REVIEW = timedelta(minutes=5)
STANDARD_REVIEW = timedelta(minutes=15)
ALERT_ACTION = "Priority confirmation deadline missed"


def review_deadline(ticket: Ticket) -> datetime:
    return ensure_utc(ticket.created_at) + (CRITICAL_REVIEW if ticket.priority == "Critical" else STANDARD_REVIEW)


def alert_overdue(db: Session, recipient: str, as_of: datetime) -> int:
    if "organization_id" not in db.info:
        raise RuntimeError("Priority alerts require a scoped workspace")
    already_alerted = select(AuditLog.id).where(
        AuditLog.ticket_id == Ticket.id, AuditLog.action == ALERT_ACTION,
    ).correlate(Ticket).exists()
    overdue = list(db.scalars(
        select(Ticket).where(
            Ticket.review_required.is_(True), ~already_alerted,
            or_(and_(Ticket.priority == "Critical", Ticket.created_at <= as_of - CRITICAL_REVIEW),
                Ticket.created_at <= as_of - STANDARD_REVIEW),
        ).order_by(Ticket.created_at, Ticket.id).limit(100).with_for_update(skip_locked=True)
    ))
    if not overdue:
        return 0

    workspace = db.info["organization_id"]
    send_service_email(
        recipient, "SupportIQ priority review overdue",
        f"{len(overdue)} new ticket(s) missed priority confirmation in workspace {workspace}. "
        f"Sign in at {settings.public_origin} and open AI Triage. Follow your incident escalation procedure.",
    )
    for ticket in overdue:
        AuditRepository().add(
            db, ticket=ticket, action=ALERT_ACTION, actor="Priority review monitor",
            details=f"Operations alert submitted after {review_deadline(ticket).isoformat()}.",
            created_at=as_of,
        )
    return len(overdue)


def main() -> None:
    if settings.environment != "production":
        raise SystemExit("The priority alert job requires the production configuration")
    try:
        recipient = validate_email(os.environ.get("SUPPORTIQ_PRIORITY_ALERT_RECIPIENT", ""),
                                   check_deliverability=False).normalized
    except EmailNotValidError:
        raise SystemExit("Set a valid operator notification address") from None
    with SessionLocal() as db:
        organizations = list(db.scalars(select(Organization.id).where(Organization.legacy.is_(False))))
    count = failures = 0
    for workspace in organizations:
        try:
            with SessionLocal.begin() as db:
                set_scope(db, workspace)
                count += alert_overdue(db, recipient, utc_now())
        except HTTPException:
            failures += 1
    print(f"Priority monitor completed: {len(organizations)} workspace(s), {count} ticket(s) alerted, "
          f"{failures} email failure(s).")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
