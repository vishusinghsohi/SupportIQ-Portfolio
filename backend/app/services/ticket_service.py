from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    AIPrediction,
    Agent,
    Customer,
    Department,
    HumanReviewDecision,
    GeneratedResponse,
    SLAPolicy,
    SLAEvent,
    Ticket,
    TicketAssignment,
    TicketCategory,
    TicketComment,
    TicketStatusHistory,
    User,
)
from app.repositories.audit_repository import AuditRepository
from app.repositories.ticket_repository import TicketRepository
from app.schemas import TicketCreate, TicketReview, TicketStatusUpdate
from app.services.time_service import ensure_utc, utc_now
from app.services.triage import TriageResult, triage_engine
from app.services.conversation_context import conversation_text


ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "New": {"AI Triaged", "Human Review", "Escalated"},
    "AI Triaged": {"Human Review", "Assigned", "Escalated"},
    "Human Review": {"Assigned", "Escalated"},
    "Assigned": {"In Progress", "Pending Customer", "Escalated"},
    "In Progress": {"Pending Customer", "Resolved", "Escalated"},
    "Pending Customer": {"In Progress", "Resolved", "Escalated"},
    "Resolved": {"Closed", "Reopened"},
    "Closed": {"Reopened"},
    "Reopened": {"Assigned", "In Progress", "Escalated"},
    "Escalated": {"Human Review", "Assigned", "In Progress", "Resolved"},
}


def _department(db: Session, name: str) -> Department:
    department = db.scalar(select(Department).where(Department.name == name))
    if not department:
        raise HTTPException(status_code=422, detail=f"Unknown department: {name}")
    return department


def _category(db: Session, name: str) -> TicketCategory | None:
    return db.scalar(select(TicketCategory).where(TicketCategory.name == name))


def _policy(db: Session, priority: str) -> SLAPolicy:
    policy = db.scalar(
        select(SLAPolicy)
        .where(SLAPolicy.priority == priority, SLAPolicy.active.is_(True))
        .order_by(SLAPolicy.version.desc())
    )
    if not policy:
        raise HTTPException(status_code=500, detail=f"No active SLA policy configured for {priority}")
    return policy


def _customer(db: Session, payload: TicketCreate) -> Customer:
    email = str(payload.customer_email).lower()
    customer = db.scalar(select(Customer).where(Customer.email == email))
    if customer:
        customer.name = payload.customer_name
        return customer
    customer = Customer(name=payload.customer_name, email=email, created_at=utc_now())
    db.add(customer)
    db.flush()
    return customer


def _record_prediction(db: Session, ticket: Ticket, triage: TriageResult, created_at: datetime) -> None:
    for task, value in (
        ("category", triage.category),
        ("priority", triage.priority),
        ("sentiment", triage.sentiment),
        ("department", triage.department),
    ):
        db.add(AIPrediction(
            ticket_id=ticket.id,
            model_version=triage.model_version,
            source=triage.source,
            task=task,
            predicted_value=value,
            confidence=triage.confidence,
            review_required=ticket.review_required,
            policy_version="triage-policy-v2",
            created_at=created_at,
        ))


def create_ticket(db: Session, payload: TicketCreate, actor: User | None = None) -> Ticket:
    repository = TicketRepository()
    triage = triage_engine.predict(payload.subject, payload.description)
    public_id = repository.next_public_id(db)
    now = utc_now()
    customer = _customer(db, payload)
    department = _department(db, triage.department)
    category = _category(db, triage.category)
    production = settings.environment == "production"
    review_required = production or triage.review_required
    priority = "High" if production and not triage.critical_rule else triage.priority
    policy = _policy(db, priority)
    status_value = "Escalated" if triage.critical_rule else "Human Review" if review_required else "AI Triaged"
    ticket = Ticket(
        public_id=public_id,
        customer_id=customer.id,
        department_id=department.id if triage.critical_rule or not review_required else None,
        category_id=category.id if category else None,
        subject=payload.subject,
        description=payload.description,
        channel=payload.channel,
        category=triage.category,
        priority=priority,
        sentiment=triage.sentiment,
        status=status_value,
        confidence=triage.confidence,
        review_required=review_required,
        ai_source=triage.source,
        model_version=triage.model_version,
        sla_policy_id=policy.id,
        sla_target_hours=policy.response_target_hours,
        sla_breached=False,
        last_activity="Ticket created and AI triage completed",
        created_at=now,
        updated_at=now,
    )
    db.add(ticket)
    db.flush()
    _record_prediction(db, ticket, triage, now)
    db.add(TicketStatusHistory(
        ticket_id=ticket.id,
        from_status=None,
        to_status=status_value,
        actor_user_id=actor.id if actor else None,
        actor_label=actor.full_name if actor else "customer portal",
        reason="Critical incident rule triggered" if triage.critical_rule else "Initial AI triage",
        created_at=now,
    ))
    deadline = now + timedelta(hours=policy.response_target_hours)
    db.add(SLAEvent(
        ticket_id=ticket.id,
        policy_id=policy.id,
        event_type="first_response",
        due_at=deadline,
        occurred_at=None,
        status="open",
        created_at=now,
    ))
    AuditRepository().add(
        db,
        ticket=ticket,
        action="Ticket created",
        actor=actor.full_name if actor else "customer portal",
        actor_user_id=actor.id if actor else None,
        details=f"Received through {payload.channel}; recommendation={triage.department}; source={triage.source}; "
                f"status={status_value}; advisory priority={triage.priority}; initial priority={priority}.",
        created_at=now,
    )
    return ticket


def review_ticket(db: Session, ticket: Ticket, payload: TicketReview, actor: User | None = None) -> Ticket:
    if ticket.status not in {"Human Review", "AI Triaged", "Escalated"}:
        raise HTTPException(status_code=409, detail="Only triage-review tickets can be approved or overridden")
    now = utc_now()
    original_priority = ticket.priority
    original_department = _department_name(db, ticket.department_id) if ticket.department_id else (recommended_department(db, ticket) or "Technical Support")
    new_priority = payload.priority or original_priority
    new_department = payload.department or (recommended_department(db, ticket) if ticket.review_required else None) or original_department
    if ticket.priority == "Critical" and original_department == "Incident Management" and not payload.department:
        new_department = original_department
    confirmation_required = requires_priority_confirmation(ticket)
    if confirmation_required and payload.priority is None:
        raise HTTPException(status_code=422, detail="Select a priority before completing review")
    if confirmation_required and new_priority == "Critical" and payload.action == "approve":
        new_department = "Incident Management"
    if payload.action == "approve" and (payload.department or (payload.priority and not confirmation_required)):
        raise HTTPException(status_code=422, detail="Use override to change the recommendation")
    if payload.action == "override" and not (payload.note or "").strip():
        raise HTTPException(status_code=422, detail="Override requires a reason")
    if ticket.priority == "Critical" and original_department == "Incident Management" and (
        new_priority != "Critical" or new_department != "Incident Management"
    ):
        raise HTTPException(status_code=409, detail="Critical incident escalation cannot be downgraded here")
    department = _department(db, new_department)
    policy = _policy(db, new_priority)
    latest_prediction = db.scalar(
        select(AIPrediction).where(AIPrediction.ticket_id == ticket.id).order_by(AIPrediction.created_at.desc())
    )
    ticket.priority = new_priority
    ticket.department_id = department.id
    ticket.sla_policy_id = policy.id
    if ticket.first_response_at is None:
        event = first_response_event(db, ticket)
        if event and event.status == "open":
            event.policy_id = policy.id
            event.due_at = ensure_utc(ticket.created_at) + timedelta(hours=policy.response_target_hours)
        ticket.sla_target_hours = policy.response_target_hours
    ticket.review_required = False
    ticket.last_activity = "Human override recorded" if payload.action == "override" else "Human review approved"
    ticket.updated_at = now
    db.add(HumanReviewDecision(
        ticket_id=ticket.id,
        prediction_id=latest_prediction.id if latest_prediction else None,
        reviewer_user_id=actor.id if actor else None,
        action=payload.action,
        original_priority=original_priority,
        new_priority=new_priority,
        original_department=original_department,
        new_department=new_department,
        note=payload.note,
        created_at=now,
    ))
    _status_history(db, ticket, "Assigned", actor, payload.note or "Human review completed")
    AuditRepository().add(
        db,
        ticket=ticket,
        action="Human override" if payload.action == "override" else "Human review approved",
        actor=actor.full_name if actor else "support operations",
        actor_user_id=actor.id if actor else None,
        details=f"Priority confirmed as {new_priority}." + (f" {payload.note}" if payload.note else ""),
        created_at=now,
    )
    return ticket


def recommended_department(db: Session, ticket: Ticket) -> str | None:
    return _prediction_value(db, ticket, "department")


def recommended_priority(db: Session, ticket: Ticket) -> str | None:
    return _prediction_value(db, ticket, "priority")


def _prediction_value(db: Session, ticket: Ticket, task: str) -> str | None:
    return db.scalar(select(AIPrediction.predicted_value).where(
        AIPrediction.ticket_id == ticket.id, AIPrediction.task == task,
    ).order_by(AIPrediction.id.desc()).limit(1))


def requires_priority_confirmation(ticket: Ticket) -> bool:
    return settings.environment == "production" and ticket.review_required


def first_response_event(db: Session, ticket: Ticket) -> SLAEvent | None:
    return db.scalar(select(SLAEvent).where(
        SLAEvent.ticket_id == ticket.id, SLAEvent.event_type == "first_response",
    ).order_by(SLAEvent.id.desc()).limit(1))


def first_response_due(ticket: Ticket) -> datetime:
    return ensure_utc(ticket.created_at) + timedelta(hours=ticket.sla_target_hours)


def first_response_breached(ticket: Ticket, as_of: datetime) -> bool:
    occurred = ensure_utc(ticket.first_response_at) if ticket.first_response_at else as_of
    return ticket.sla_breached or occurred > first_response_due(ticket)


def add_comment(db: Session, ticket: Ticket, body: str, visibility: str, actor: User, staff: bool) -> TicketComment:
    if staff and visibility == "public" and requires_priority_confirmation(ticket):
        raise HTTPException(status_code=409, detail="Confirm the ticket priority before replying to the customer")
    now = utc_now()
    comment = TicketComment(ticket_id=ticket.id, author_user_id=actor.id, body=body, visibility=visibility, created_at=now)
    db.add(comment)
    if staff and visibility == "public" and ticket.first_response_at is None:
        ticket.first_response_at = now
        ticket.sla_breached = first_response_breached(ticket, now)
        event = first_response_event(db, ticket)
        if event is None:
            event = SLAEvent(ticket_id=ticket.id, policy_id=ticket.sla_policy_id, event_type="first_response",
                             due_at=first_response_due(ticket), created_at=now)
            db.add(event)
        event.occurred_at = now
        event.status = "breached" if ticket.sla_breached else "met"
    ticket.updated_at = now
    # Keep internal activity out of customer-visible ticket metadata.
    if visibility == "public":
        ticket.last_activity = "Support replied" if staff else "Customer commented"
    db.flush()
    if not staff and visibility == "public":
        reassess_customer_update(db, ticket, actor)
    return comment


def reassess_customer_update(db: Session, ticket: Ticket, actor: User) -> None:
    """Invalidate unsent drafts and record advisory triage without changing confirmed SLA."""
    now = utc_now()
    drafts = list(db.scalars(select(GeneratedResponse).where(
        GeneratedResponse.ticket_id == ticket.id,
        GeneratedResponse.organization_id == ticket.organization_id,
        GeneratedResponse.approval_status.in_(("draft", "approved")),
    ).with_for_update()))
    for draft in drafts:
        draft.approval_status = "stale"
    # Closed/resolved tickets require an explicit reopen, not an implicit status change.
    if ticket.status not in {"Resolved", "Closed"}:
        triage = triage_engine.predict(ticket.subject, conversation_text(db, ticket))
        # Keep confirmed critical incident routing protected; predictions remain advisory.
        ticket.review_required = True
        _record_prediction(db, ticket, triage, now)
        ticket.category = triage.category
        category = _category(db, triage.category)
        ticket.category_id = category.id if category else None
        ticket.sentiment = triage.sentiment
        ticket.confidence = triage.confidence
        ticket.ai_source = triage.source
        ticket.model_version = triage.model_version
        _status_history(db, ticket, "Human Review", actor, "Customer provided new information; review required")
        ticket.last_activity = "Customer update requires human review"
    AuditRepository().add(db, ticket=ticket, action="Customer conversation updated",
                          actor=actor.full_name, actor_user_id=actor.id,
                          details=f"Invalidated {len(drafts)} unsent draft(s); confirmed priority unchanged.",
                          created_at=now)


def allowed_statuses(ticket: Ticket) -> set[str]:
    options = ALLOWED_TRANSITIONS.get(ticket.status, set())
    return options & {"Escalated", "Human Review"} if ticket.review_required else options


def _department_name(db: Session, department_id: int | None) -> str:
    if not department_id:
        return "Technical Support"
    department = db.get(Department, department_id)
    return department.name if department else "Technical Support"


def _status_history(db: Session, ticket: Ticket, new_status: str, actor: User | None, reason: str | None) -> None:
    old_status = ticket.status
    if old_status == new_status:
        return
    now = utc_now()
    ticket.status = new_status
    ticket.updated_at = now
    if new_status == "Resolved" and not ticket.resolved_at:
        ticket.resolved_at = now
    if new_status == "Closed" and not ticket.closed_at:
        ticket.closed_at = now
    if new_status == "Reopened":
        ticket.resolved_at = None
        ticket.closed_at = None
    ticket.last_activity = f"Status changed to {new_status}"
    db.add(TicketStatusHistory(
        ticket_id=ticket.id,
        from_status=old_status,
        to_status=new_status,
        actor_user_id=actor.id if actor else None,
        actor_label=actor.full_name if actor else "system",
        reason=reason,
        created_at=now,
    ))
    AuditRepository().add(
        db,
        ticket=ticket,
        action="Status changed",
        actor=actor.full_name if actor else "system",
        actor_user_id=actor.id if actor else None,
        details=f"{old_status} -> {new_status}" + (f": {reason}" if reason else ""),
        created_at=now,
    )


def change_status(db: Session, ticket: Ticket, payload: TicketStatusUpdate, actor: User | None = None) -> Ticket:
    allowed = allowed_statuses(ticket)
    if payload.status not in allowed:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Invalid transition from {ticket.status} to {payload.status}")
    _status_history(db, ticket, payload.status, actor, payload.reason)
    return ticket


def assign_ticket(db: Session, ticket: Ticket, agent_id: int, actor: User | None = None) -> Ticket:
    if ticket.review_required:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Human review is required before assignment")
    agent = db.get(Agent, agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    account = db.get(User, agent.user_id)
    if not agent.is_available or not account or not account.is_active or ticket.status in {"Resolved", "Closed"}:
        raise HTTPException(status_code=409, detail="Agent or ticket is unavailable for assignment")
    if ticket.priority == "Critical" and _department_name(db, ticket.department_id) == "Incident Management" and agent.department_id != ticket.department_id:
        raise HTTPException(status_code=409, detail="Critical incidents require an Incident Management agent")
    now = utc_now()
    previous = db.scalar(
        select(TicketAssignment)
        .where(TicketAssignment.ticket_id == ticket.id, TicketAssignment.unassigned_at.is_(None))
        .order_by(TicketAssignment.assigned_at.desc())
    )
    if previous and previous.agent_id == agent_id:
        return ticket
    if previous:
        previous.unassigned_at = now
    ticket.assigned_agent_id = agent_id
    if ticket.department_id is None:
        ticket.department_id = agent.department_id
    if ticket.status in {"AI Triaged", "Human Review", "Reopened", "Escalated"}:
        _status_history(db, ticket, "Assigned", actor, "Ticket assigned to an agent")
    else:
        ticket.updated_at = now
        ticket.last_activity = "Assignment updated"
    db.add(TicketAssignment(
        ticket_id=ticket.id,
        agent_id=agent_id,
        assigned_by_user_id=actor.id if actor else None,
        assigned_at=now,
    ))
    AuditRepository().add(
        db,
        ticket=ticket,
        action="Assignment updated",
        actor=actor.full_name if actor else "system",
        actor_user_id=actor.id if actor else None,
        details=f"Assigned to agent {agent_id}.",
        created_at=now,
    )
    return ticket
