from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Ticket


class AuditRepository:
    def list(self, db: Session, limit: int = 25) -> list[AuditLog]:
        return list(db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all())

    def add(
        self,
        db: Session,
        *,
        ticket: Ticket | None,
        action: str,
        actor: str,
        details: str,
        actor_user_id: int | None = None,
        created_at=None,
    ) -> AuditLog:
        from app.services.time_service import utc_now

        event = AuditLog(
            ticket_id=ticket.id if ticket else None,
            actor_user_id=actor_user_id,
            action=action,
            actor=actor,
            details=details,
            created_at=created_at or utc_now(),
        )
        db.add(event)
        return event
