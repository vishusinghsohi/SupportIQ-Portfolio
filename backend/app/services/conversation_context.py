"""Bounded, tenant-scoped public conversation context for local AI retrieval."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Ticket, TicketComment


def conversation_text(db: Session, ticket: Ticket) -> str:
    original = f"{ticket.subject}\n{ticket.description}"
    recent = list(db.scalars(select(TicketComment.body).where(
        TicketComment.ticket_id == ticket.id,
        TicketComment.organization_id == ticket.organization_id,
        TicketComment.visibility == "public",
    ).order_by(TicketComment.id.desc()).limit(12)))
    # Put recent updates first so a long original description does not hide them.
    return "\n".join([*(body[:1000] for body in recent), original[:5000]])[:17000]
