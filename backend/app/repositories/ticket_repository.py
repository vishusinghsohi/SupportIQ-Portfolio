from __future__ import annotations

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.models import Customer, Department, Ticket, TicketCategory


class TicketRepository:
    def list(
        self,
        db: Session,
        *,
        search: str | None = None,
        status: str | None = None,
        priority: str | None = None,
        department: str | None = None,
        review_required: bool | None = None,
        limit: int = 100,
        offset: int = 0,
        customer_email: str | None = None,
    ) -> list[Ticket]:
        query = select(Ticket).join(Customer, Ticket.customer_id == Customer.id).outerjoin(
            Department, Ticket.department_id == Department.id
        )
        if customer_email:
            query = query.where(Customer.email == customer_email)
        if search:
            needle = f"%{search.lower()}%"
            query = query.where(
                or_(
                    Ticket.public_id.ilike(needle),
                    Ticket.subject.ilike(needle),
                    Ticket.description.ilike(needle),
                    Customer.name.ilike(needle),
                )
            )
        if status:
            query = query.where(Ticket.status == status)
        if priority:
            query = query.where(Ticket.priority == priority)
        if department:
            query = query.where(Department.name == department)
        if review_required is not None:
            query = query.where(Ticket.review_required.is_(review_required))
        return list(db.scalars(query.order_by(Ticket.created_at.desc(), Ticket.id.desc()).offset(offset).limit(limit)).all())

    def get(self, db: Session, public_id: str) -> Ticket | None:
        return db.scalar(select(Ticket).where(Ticket.public_id == public_id))

    def get_customer(self, db: Session, email: str) -> Customer | None:
        return db.scalar(select(Customer).where(Customer.email == email.lower()))

    def get_department(self, db: Session, name: str) -> Department | None:
        return db.scalar(select(Department).where(Department.name == name))

    def get_category(self, db: Session, name: str) -> TicketCategory | None:
        return db.scalar(select(TicketCategory).where(TicketCategory.name == name))

    def next_public_id(self, db: Session) -> str:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(32849012)"))
        ids = db.scalars(select(Ticket.public_id)).all()
        numbers = [int(value.split("-", 1)[1]) for value in ids if value.startswith("SUP-") and value.split("-", 1)[1].isdigit()]
        return f"SUP-{max(numbers, default=1000) + 1}"
