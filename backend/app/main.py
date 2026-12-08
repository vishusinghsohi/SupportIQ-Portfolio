from __future__ import annotations

from collections import Counter
import asyncio
from contextlib import suppress
import json
import logging
from time import perf_counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, load_only
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_current_user, require_roles, user_roles
from app.api.accounts import router as account_router
from app.models.accounts import Organization
from app.core.config import settings
from app.core.rate_limit import limit_api_requests
from app.db import Base, SessionLocal, engine, get_db
from app.models import (
    AIPrediction,
    AuditLog,
    CustomerFeedback,
    GeneratedResponse,
    HumanReviewDecision,
    TicketComment,
    Agent,
    Customer,
    Department,
    KnowledgeBaseDocument,
    ModelVersion,
    SLAPolicy,
    Ticket,
    TicketStatusHistory,
    User,
)
from app.schemas import (
    AuditLogResponse,
    Dashboard,
    DepartmentCreate,
    Priority,
    SLATargetUpdate,
    FeedbackCreate,
    FeedbackResponse,
    TicketCommentCreate,
    TicketCommentResponse,
    KnowledgeBaseCreate,
    KnowledgeBaseDocumentResponse,
    TicketAssignmentRequest,
    TicketCreate,
    TicketReview,
    TicketResponse,
    TicketStatusUpdate,
    ResponseDraftResponse,
)
from app.services.seed import seed_reference_data
from app.services.ticket_service import (
    add_comment, allowed_statuses, assign_ticket, change_status, create_ticket,
    first_response_breached, first_response_due, recommended_department, recommended_priority,
    requires_priority_confirmation, review_ticket,
)
from app.services.triage import triage_engine
from app.services.priority_review import review_deadline
from app.services.response_assistant import build_response_draft
from app.services.semantic_search import encoder, index_documents
from app.services import self_service


def initialise_application() -> None:
    with SessionLocal() as db:
        if settings.auto_create_schema:
            Base.metadata.create_all(bind=engine)
        if settings.environment == "production":
            verify_database_boundary(db)
        else:
            seed_reference_data(db)
            db.commit()


def verify_database_boundary(db: Session) -> None:
    protected = db.scalar(text("""
        SELECT NOT (role.rolsuper OR role.rolbypassrls)
            AND current_database() IS NOT NULL
            AND EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relname = 'tickets'
                  AND c.relrowsecurity AND c.relforcerowsecurity
                  AND NOT pg_has_role(c.relowner, 'MEMBER'))
        FROM pg_roles role WHERE role.rolname = current_user
    """))
    version = db.scalar(text("SELECT version_num FROM alembic_version"))
    if not protected or version != "0005_tenant_boundary":
        raise RuntimeError("Production requires a migrated database and a separate restricted runtime role")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialise_application()
    if settings.environment == "production" and settings.semantic_search:
        try:
            encoder()
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            logging.getLogger(__name__).warning("Semantic encoder warmup unavailable (%s)", type(exc).__name__)
    cleanup = asyncio.create_task(expire_account_actions()) if settings.portfolio_self_service else None
    try:
        yield
    finally:
        if cleanup:
            cleanup.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup


def clean_account_actions() -> None:
    with SessionLocal.begin() as db:
        self_service.purge_expired_actions(db)


async def expire_account_actions() -> None:
    while True:
        try:
            await run_in_threadpool(clean_account_actions)
        except SQLAlchemyError:
            logging.getLogger(__name__).warning("Account action cleanup failed")
        await asyncio.sleep(3600)


access_log = logging.getLogger("uvicorn.error")

app = FastAPI(
    title="SupportIQ API",
    version="0.4.0-beta",
    lifespan=lifespan,
    description="Workspace-scoped support operations and governed triage.",
    docs_url=None if settings.environment == "production" else "/docs",
    redoc_url=None if settings.environment == "production" else "/redoc",
    openapi_url=None if settings.environment == "production" else "/openapi.json",
)
app.middleware("http")(limit_api_requests)
app.include_router(account_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# Legacy unit tests construct TestClient without entering its lifespan.
if settings.environment == "test":
    initialise_application()


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": [
        {"field": ".".join(str(part) for part in issue["loc"]), "message": issue["msg"]}
        for issue in exc.errors()
    ]}, status_code=422)


@app.middleware("http")
async def prevent_sensitive_caching(request: Request, call_next):
    started = perf_counter()
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if settings.environment == "production" and request.url.path != "/api/health":
            route = request.scope.get("route")
            access_log.info(json.dumps({"event": "api_request", "method": request.method,
                "route": getattr(route, "path", "unmatched"), "status": response.status_code,
                "duration_ms": round((perf_counter() - started) * 1000)}))
    return response


def _ticket_response(db: Session, ticket: Ticket) -> TicketResponse:
    customer = db.get(Customer, ticket.customer_id)
    department = db.get(Department, ticket.department_id) if ticket.department_id else None
    assigned_agent_name: str | None = None
    if ticket.assigned_agent_id:
        agent = db.get(Agent, ticket.assigned_agent_id)
        if agent:
            agent_user = db.get(User, agent.user_id)
            assigned_agent_name = agent_user.full_name if agent_user else None
    return TicketResponse(
        id=ticket.public_id,
        subject=ticket.subject,
        description=ticket.description,
        customer_name=customer.name if customer else "Unknown customer",
        customer_email=customer.email if customer else "unknown@example.invalid",
        channel=ticket.channel,
        category=ticket.category or "Unclassified",
        priority=ticket.priority,
        sentiment=ticket.sentiment or "Neutral",
        department=department.name if department else "Unassigned",
        status=ticket.status,
        confidence=ticket.confidence or 0.0,
        review_required=ticket.review_required,
        ai_source=ticket.ai_source,
        assigned_agent=assigned_agent_name,
        assigned_agent_id=ticket.assigned_agent_id,
        allowed_statuses=sorted(allowed_statuses(ticket)),
        recommended_department=recommended_department(db, ticket),
        recommended_priority=recommended_priority(db, ticket) if requires_priority_confirmation(ticket) else None,
        priority_confirmation_required=requires_priority_confirmation(ticket),
        priority_review_due_at=review_deadline(ticket) if requires_priority_confirmation(ticket) else None,
        created_at=ticket.created_at,
        first_response_at=ticket.first_response_at,
        resolved_at=ticket.resolved_at,
        sla_due_at=first_response_due(ticket),
        sla_target_hours=ticket.sla_target_hours,
        sla_breached=first_response_breached(ticket, datetime.now(timezone.utc)),
        last_activity=ticket.last_activity,
    )


def _actor_can_see_all(user: User, db: Session) -> bool:
    return bool(set(user_roles(db, user.id)).intersection({"support_agent", "support_manager", "administrator"}))


def _ticket_for_user(db: Session, public_id: str, user: User, *, lock: bool = False) -> Ticket:
    query = select(Ticket).where(Ticket.public_id == public_id)
    ticket = db.scalar(query.with_for_update() if lock else query)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if not _actor_can_see_all(user, db):
        customer = db.get(Customer, ticket.customer_id)
        if not customer or customer.email != self_service.customer_email(db, user):
            raise HTTPException(status_code=403, detail="Customers may only access their own tickets")
    return ticket


def _dashboard_metrics(db: Session, user: User | None = None) -> Dashboard:
    scoped = user is not None and not _actor_can_see_all(user, db)
    query = (
        select(Ticket, Department.name)
        .outerjoin(Department, Ticket.department_id == Department.id)
        .options(load_only(Ticket.status, Ticket.priority, Ticket.created_at, Ticket.first_response_at,
                           Ticket.resolved_at, Ticket.sla_target_hours, Ticket.sla_breached, Ticket.sentiment))
    )
    if scoped:
        query = query.join(Customer).where(Customer.email == self_service.customer_email(db, user))
    rows = db.execute(query).all()
    tickets = [ticket for ticket, _ in rows]
    total = len(tickets)
    resolved = sum(ticket.status in {"Resolved", "Closed"} for ticket in tickets)
    open_count = total - resolved
    critical = sum(ticket.priority == "Critical" for ticket in tickets)
    responded = [
        (ticket.first_response_at - ticket.created_at).total_seconds() / 60
        for ticket in tickets
        if ticket.first_response_at
    ]
    resolution_hours = [
        (ticket.resolved_at - ticket.created_at).total_seconds() / 3600
        for ticket in tickets
        if ticket.resolved_at
    ]
    as_of = datetime.now(timezone.utc)
    breaches = measured = 0
    for ticket in tickets:
        breached = first_response_breached(ticket, as_of)
        breaches += breached
        measured += bool(ticket.first_response_at) or breached
    compliant = measured - breaches
    review_scope = select(
        func.count(), func.count().filter(HumanReviewDecision.action == "override")
    ).select_from(HumanReviewDecision)
    predicted = select(
        func.count(AIPrediction.ticket_id.distinct()),
        func.count(AIPrediction.ticket_id.distinct()).filter(AIPrediction.review_required.is_(False)),
    ).where(AIPrediction.task == "category")
    if scoped:
        ticket_ids = select(Ticket.id).join(Customer).where(Customer.email == self_service.customer_email(db, user))
        review_scope = review_scope.where(HumanReviewDecision.ticket_id.in_(ticket_ids))
        predicted = predicted.where(AIPrediction.ticket_id.in_(ticket_ids))
    predicted_count, eligible_count = db.execute(predicted).one()
    reviewed, overrides = db.execute(review_scope).one()
    department_counts = Counter(name if name is not None else "Unassigned" for _, name in rows)
    sentiment_counts = Counter(ticket.sentiment or "Neutral" for ticket in tickets)
    volume = Counter(ticket.created_at.strftime("%a") for ticket in tickets)
    ordered_days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    latest_model = db.scalar(select(ModelVersion).where(ModelVersion.task == "category").order_by(ModelVersion.created_at.desc()))
    metrics = latest_model.metrics if latest_model else None
    accuracy = float(metrics["accuracy"]) if metrics and metrics.get("operationally_verified") and metrics.get("accuracy") is not None else None
    verified_count = int(metrics.get("evaluation_rows", 0)) if metrics and metrics.get("operationally_verified") else 0
    return Dashboard(
        total_tickets=total,
        open_tickets=open_count,
        resolved_tickets=resolved,
        critical_tickets=critical,
        average_first_response_minutes=round(sum(responded) / len(responded)) if responded else None,
        average_resolution_hours=round(sum(resolution_hours) / len(resolution_hours), 1) if resolution_hours else None,
        sla_compliance_rate=round(compliant / measured * 100, 1) if measured else None,
        sla_breach_rate=round(breaches / measured * 100, 1) if measured else None,
        ai_automation_coverage=round(eligible_count / predicted_count * 100, 1) if predicted_count else 0,
        human_override_rate=round(overrides / reviewed * 100, 1) if reviewed else 0,
        verified_label_count=verified_count,
        classification_accuracy=accuracy,
        classification_accuracy_note=(
            "Measured on the registered verified evaluation set."
            if accuracy is not None
            else "No verified evaluation report is registered; accuracy is intentionally unavailable."
        ),
        volume_by_day=[{"day": day, "tickets": volume[day]} for day in ordered_days],
        department_load=[{"department": name, "tickets": count} for name, count in department_counts.most_common()],
        sentiment_trend=[{"sentiment": sentiment, "tickets": sentiment_counts[sentiment]} for sentiment in ("Positive", "Neutral", "Negative")],
    )


@app.get("/api/health")
def health(response: Response, db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
        database_status = "ok"
    except Exception:
        response.status_code = 503
        database_status = "degraded"
    return {
        "status": "ok" if database_status == "ok" else "degraded",
        "service": "SupportIQ API",
        "database": database_status,
        "ai_mode": triage_engine.source,
        "auth_mode": "enabled" if settings.auth_enabled else "development bypass",
    }


@app.get("/api/dashboard", response_model=Dashboard)
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Dashboard:
    return _dashboard_metrics(db, user)


@app.get("/api/tickets", response_model=list[TicketResponse])
def list_tickets(
    search: str | None = Query(default=None, max_length=100),
    status_value: str | None = Query(default=None, alias="status", max_length=40),
    priority: str | None = Query(default=None, max_length=16),
    department: str | None = Query(default=None, max_length=80),
    review_required: bool | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TicketResponse]:
    from app.repositories.ticket_repository import TicketRepository

    repository = TicketRepository()
    tickets = repository.list(
        db, search=search, status=status_value, priority=priority, department=department, review_required=review_required,
        limit=limit, offset=offset,
        customer_email=None if _actor_can_see_all(user, db) else self_service.customer_email(db, user),
    )
    return [_ticket_response(db, ticket) for ticket in tickets]


@app.get("/api/tickets/{ticket_id}", response_model=TicketResponse)
def get_ticket(ticket_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> TicketResponse:
    return _ticket_response(db, _ticket_for_user(db, ticket_id, user))


@app.post("/api/tickets", response_model=TicketResponse, status_code=201)
def create_ticket_endpoint(
    payload: TicketCreate,
    user: User = Depends(require_roles("customer", "support_agent", "support_manager", "administrator")),
    db: Session = Depends(get_db),
) -> TicketResponse:
    roles = set(user_roles(db, user.id))
    if db.info.get("portfolio_workspace") or roles == {"customer"}:
        if str(payload.customer_email).lower() != self_service.customer_email(db, user):
            raise HTTPException(status_code=403, detail="Customers may only create tickets for their own email address")
    try:
        self_service.require_ticket_capacity(db)
        ticket = create_ticket(db, payload, user)
        db.flush()
        result = _ticket_response(db, ticket)
        db.commit()
        return result
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ticket could not be saved because of a data-integrity conflict") from exc


@app.post("/api/tickets/{ticket_id}/review", response_model=TicketResponse)
def review_ticket_endpoint(
    ticket_id: str,
    payload: TicketReview,
    user: User = Depends(require_roles("support_agent", "support_manager", "administrator")),
    db: Session = Depends(get_db),
) -> TicketResponse:
    ticket = _ticket_for_user(db, ticket_id, user, lock=True)
    try:
        updated = review_ticket(db, ticket, payload, user)
        db.commit()
        db.refresh(updated)
        return _ticket_response(db, updated)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Review decision could not be saved") from exc


@app.patch("/api/tickets/{ticket_id}/status", response_model=TicketResponse)
def update_ticket_status(
    ticket_id: str,
    payload: TicketStatusUpdate,
    user: User = Depends(require_roles("support_agent", "support_manager", "administrator")),
    db: Session = Depends(get_db),
) -> TicketResponse:
    ticket = _ticket_for_user(db, ticket_id, user, lock=True)
    updated = change_status(db, ticket, payload, user)
    db.commit()
    db.refresh(updated)
    return _ticket_response(db, updated)


@app.post("/api/tickets/{ticket_id}/assignment", response_model=TicketResponse)
def assign_ticket_endpoint(
    ticket_id: str,
    payload: TicketAssignmentRequest,
    user: User = Depends(require_roles("support_agent", "support_manager", "administrator")),
    db: Session = Depends(get_db),
) -> TicketResponse:
    ticket = _ticket_for_user(db, ticket_id, user, lock=True)
    updated = assign_ticket(db, ticket, payload.agent_id, user)
    db.commit()
    db.refresh(updated)
    return _ticket_response(db, updated)


@app.get("/api/tickets/{ticket_id}/history")
def ticket_history(ticket_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict[str, object]]:
    ticket = _ticket_for_user(db, ticket_id, user)
    history = db.scalars(
        select(TicketStatusHistory).where(TicketStatusHistory.ticket_id == ticket.id).order_by(TicketStatusHistory.created_at.asc())
    ).all()
    staff = _actor_can_see_all(user, db)
    return [
        {
            "id": event.id,
            "from_status": event.from_status,
            "to_status": event.to_status,
            "actor": event.actor_label if staff else "SupportIQ",
            "reason": event.reason if staff else None,
            "created_at": event.created_at,
        }
        for event in history
    ]


@app.get("/api/knowledge-base", response_model=list[KnowledgeBaseDocumentResponse])
def knowledge_base(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[KnowledgeBaseDocumentResponse]:
    documents = db.scalars(select(KnowledgeBaseDocument).where(KnowledgeBaseDocument.fictional_demo.is_(db.info["organization_id"] == 1)).order_by(KnowledgeBaseDocument.updated_at.desc())).all()
    return [
        KnowledgeBaseDocumentResponse(
            id=document.public_id,
            title=document.title,
            category=document.category,
            summary=document.content,
            source=document.source_uri or "SupportIQ source",
            updated_at=document.updated_at,
        )
        for document in documents
    ]


@app.post("/api/knowledge-base", response_model=KnowledgeBaseDocumentResponse, status_code=201)
def add_knowledge_document(
    payload: KnowledgeBaseCreate, user: User = Depends(require_roles("administrator", "support_manager")),
    db: Session = Depends(get_db),
) -> KnowledgeBaseDocumentResponse:
    if db.info["organization_id"] == 1:
        raise HTTPException(status_code=403, detail="Use a beta workspace to add a policy")
    now = datetime.now(timezone.utc)
    document = KnowledgeBaseDocument(public_id=f"KB-{uuid4().hex}", title=payload.title, category=payload.category,
                                     content=payload.content, fictional_demo=False, updated_at=now)
    db.add(document)
    db.flush()
    if settings.semantic_search and db.get_bind().dialect.name == "postgresql":
        try:
            with db.begin_nested():
                index_documents(db, document.id)
        except (ImportError, OSError, ValueError, RuntimeError, SQLAlchemyError) as exc:
            access_log.warning("Knowledge encoding unavailable (%s)", type(exc).__name__)
    db.add(AuditLog(actor_user_id=user.id, actor=user.full_name, action="Knowledge article added",
                    details=document.public_id, created_at=now))
    db.commit()
    return KnowledgeBaseDocumentResponse(id=document.public_id, title=document.title, category=document.category,
                                         summary=document.content, source="Workspace policy", updated_at=now)


def _response_draft_response(db: Session, draft: GeneratedResponse) -> ResponseDraftResponse:
    ticket = db.get(Ticket, draft.ticket_id)
    return ResponseDraftResponse(
        id=draft.id,
        ticket_id=ticket.public_id if ticket else "unknown",
        provider=draft.provider,
        model_version=draft.model_version,
        body=draft.body,
        source_document_ids=draft.source_document_ids or [],
        approval_status=draft.approval_status,
        created_at=draft.created_at,
        approved_at=draft.approved_at,
    )


@app.post("/api/tickets/{ticket_id}/response-draft", response_model=ResponseDraftResponse)
def create_response_draft(
    ticket_id: str,
    user: User = Depends(require_roles("support_agent", "support_manager", "administrator")),
    db: Session = Depends(get_db),
) -> ResponseDraftResponse:
    ticket = _ticket_for_user(db, ticket_id, user, lock=True)
    if db.info.get("portfolio_workspace") and db.scalar(select(func.count()).select_from(GeneratedResponse)
            .where(GeneratedResponse.ticket_id == ticket.id)) >= 12:
        raise HTTPException(status_code=409, detail="This portfolio ticket has reached its draft limit")
    result = build_response_draft(db, ticket)
    now = datetime.now(timezone.utc)
    draft = GeneratedResponse(
        ticket_id=ticket.id,
        provider=result.provider,
        model_version=result.model,
        body=result.body,
        source_document_ids=result.source_ids,
        approval_status=result.status,
        created_at=now,
    )
    db.add(draft)
    db.add(AuditLog(
        ticket_id=ticket.id,
        actor_user_id=user.id,
        action="Response draft created",
        actor=user.full_name,
        details=f"Provider={result.provider}; state={result.status}; sources={len(result.source_ids)}.",
        created_at=now,
    ))
    db.commit()
    db.refresh(draft)
    return _response_draft_response(db, draft)


@app.get("/api/tickets/{ticket_id}/response-drafts", response_model=list[ResponseDraftResponse])
def list_response_drafts(
    ticket_id: str,
    user: User = Depends(require_roles("support_agent", "support_manager", "administrator")),
    db: Session = Depends(get_db),
) -> list[ResponseDraftResponse]:
    ticket = _ticket_for_user(db, ticket_id, user)
    drafts = db.scalars(
        select(GeneratedResponse).where(GeneratedResponse.ticket_id == ticket.id).order_by(GeneratedResponse.created_at.desc())
    ).all()
    return [_response_draft_response(db, draft) for draft in drafts]


def _lock_response_draft(db: Session, draft_id: int) -> tuple[Ticket, GeneratedResponse]:
    # Both callers require an agent role. Scope both queries and take the
    # ticket lock before the draft lock, just as customer comments do.
    ticket_pk = db.scalar(select(GeneratedResponse.ticket_id).where(GeneratedResponse.id == draft_id))
    ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_pk).with_for_update())
    if ticket is None:
        raise HTTPException(status_code=404, detail="Response draft not found")
    draft = db.scalar(select(GeneratedResponse).where(
        GeneratedResponse.id == draft_id, GeneratedResponse.ticket_id == ticket.id
    ).with_for_update().execution_options(populate_existing=True))
    if draft is None:
        raise HTTPException(status_code=404, detail="Response draft not found")
    return ticket, draft


@app.post("/api/response-drafts/{draft_id}/approve", response_model=ResponseDraftResponse)
def approve_response_draft(
    draft_id: int,
    user: User = Depends(require_roles("support_agent", "support_manager", "administrator")),
    db: Session = Depends(get_db),
) -> ResponseDraftResponse:
    ticket, draft = _lock_response_draft(db, draft_id)
    if draft.approval_status != "draft" or not draft.source_document_ids or draft.body.startswith("Draft blocked:"):
        raise HTTPException(status_code=409, detail="Only draft responses can be approved")
    now = datetime.now(timezone.utc)
    draft.approval_status = "approved"
    draft.approved_by_user_id = user.id
    draft.approved_at = now
    db.add(AuditLog(
        ticket_id=ticket.id,
        actor_user_id=user.id,
        action="Response draft approved",
        actor=user.full_name,
        details="Draft approved. An agent must separately publish it to the ticket.",
        created_at=now,
    ))
    db.commit()
    db.refresh(draft)
    return _response_draft_response(db, draft)


@app.post("/api/response-drafts/{draft_id}/send", response_model=ResponseDraftResponse)
def send_response_draft(
    draft_id: int,
    user: User = Depends(require_roles("support_agent", "support_manager", "administrator")),
    db: Session = Depends(get_db),
) -> ResponseDraftResponse:
    ticket, draft = _lock_response_draft(db, draft_id)
    if draft.approval_status == "sent":
        return _response_draft_response(db, draft)
    if draft.approval_status != "approved":
        raise HTTPException(status_code=409, detail="Approve the response before publishing")
    add_comment(db, ticket, draft.body, "public", user, staff=True)
    draft.approval_status = "sent"
    db.add(AuditLog(ticket_id=ticket.id, actor_user_id=user.id, actor=user.full_name,
                    action="Approved response published", details=f"Draft {draft.id}; provider={draft.provider}.",
                    created_at=datetime.now(timezone.utc)))
    db.commit()
    return _response_draft_response(db, draft)


def _comment_response(comment: TicketComment, author: str) -> TicketCommentResponse:
    return TicketCommentResponse(id=comment.id, body=comment.body, visibility=comment.visibility,
                                 author=author, created_at=comment.created_at)


@app.get("/api/tickets/{ticket_id}/comments", response_model=list[TicketCommentResponse])
def ticket_comments(ticket_id: str, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)) -> list[TicketCommentResponse]:
    ticket = _ticket_for_user(db, ticket_id, user)
    query = select(TicketComment, User.full_name).outerjoin(User).where(TicketComment.ticket_id == ticket.id)
    if not _actor_can_see_all(user, db):
        query = query.where(TicketComment.visibility == "public")
    return [_comment_response(comment, author or "Former user")
            for comment, author in db.execute(query.order_by(TicketComment.id))]


@app.post("/api/tickets/{ticket_id}/comments", response_model=TicketCommentResponse, status_code=201)
def add_ticket_comment(ticket_id: str, payload: TicketCommentCreate, user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)) -> TicketCommentResponse:
    ticket = _ticket_for_user(db, ticket_id, user, lock=True)
    staff = _actor_can_see_all(user, db)
    if not staff and payload.visibility == "internal":
        raise HTTPException(status_code=403, detail="Internal notes require a support role")
    if db.info.get("portfolio_workspace") and db.scalar(select(func.count()).select_from(TicketComment)
            .where(TicketComment.ticket_id == ticket.id)) >= 40:
        raise HTTPException(status_code=409, detail="This portfolio ticket has reached its comment limit")
    comment = add_comment(db, ticket, payload.body, payload.visibility, user, staff)
    db.commit()
    return _comment_response(comment, user.full_name)


@app.get("/api/tickets/{ticket_id}/feedback", response_model=FeedbackResponse | None)
def ticket_feedback(ticket_id: str, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)) -> FeedbackResponse | None:
    ticket = _ticket_for_user(db, ticket_id, user)
    feedback = db.scalar(select(CustomerFeedback).where(CustomerFeedback.ticket_id == ticket.id))
    if feedback and feedback.rating is not None:
        return FeedbackResponse(rating=feedback.rating, comment=feedback.comment, created_at=feedback.created_at)
    return None


@app.post("/api/tickets/{ticket_id}/feedback", response_model=FeedbackResponse, status_code=201)
def submit_feedback(ticket_id: str, payload: FeedbackCreate, user: User = Depends(require_roles("customer")),
                    db: Session = Depends(get_db)) -> FeedbackResponse:
    ticket = _ticket_for_user(db, ticket_id, user, lock=True)
    customer = db.get(Customer, ticket.customer_id)
    if not customer or customer.email != self_service.customer_email(db, user):
        raise HTTPException(status_code=403, detail="Feedback requires the ticket owner")
    if ticket.status not in {"Resolved", "Closed"}:
        raise HTTPException(status_code=409, detail="Feedback opens after resolution")
    if db.scalar(select(CustomerFeedback.id).where(CustomerFeedback.ticket_id == ticket.id)):
        raise HTTPException(status_code=409, detail="Feedback has already been submitted")
    now = datetime.now(timezone.utc)
    db.add(CustomerFeedback(ticket_id=ticket.id, rating=payload.rating, comment=payload.comment, created_at=now))
    db.commit()
    return FeedbackResponse(**payload.model_dump(), created_at=now)


@app.get("/api/audit-logs", response_model=list[AuditLogResponse])
def audit_logs(
    limit: int = Query(default=25, ge=1, le=100),
    user: User = Depends(require_roles("support_agent", "support_manager", "administrator")),
    db: Session = Depends(get_db),
) -> list[AuditLogResponse]:
    events = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    result: list[AuditLogResponse] = []
    for event in events:
        ticket = db.get(Ticket, event.ticket_id) if event.ticket_id else None
        result.append(AuditLogResponse(
            id=f"AUD-{event.id:04d}",
            ticket_id=ticket.public_id if ticket else None,
            action=event.action,
            actor=event.actor,
            details=event.details,
            created_at=event.created_at,
        ))
    return result


@app.get("/api/policy")
def active_policy(
    user: User = Depends(require_roles("support_agent", "support_manager", "administrator")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    policies = db.scalars(select(SLAPolicy).where(SLAPolicy.active.is_(True)).order_by(SLAPolicy.version))
    return {"provider": settings.rag_provider, "semantic_search": settings.semantic_search,
            "review_threshold": settings.triage_confidence_threshold,
            "sla": {policy.priority: policy.response_target_hours for policy in policies}}


@app.get("/api/departments")
def departments(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict[str, object]]:
    return [{"id": item.id, "name": item.name} for item in db.scalars(select(Department).order_by(Department.name)).all()]


@app.post("/api/departments", status_code=201)
def create_department(payload: DepartmentCreate, user: User = Depends(require_roles("administrator")),
                      db: Session = Depends(get_db)) -> dict[str, object]:
    item = Department(name=payload.name, created_at=datetime.now(timezone.utc))
    db.add(item)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="A department with that name already exists") from exc
    db.add(AuditLog(actor_user_id=user.id, actor=user.full_name, action="Department created",
                    details=f"Department ID={item.id}", created_at=item.created_at))
    db.commit()
    return {"id": item.id, "name": item.name}


@app.put("/api/policy/sla/{priority}")
def update_sla_target(priority: Priority, payload: SLATargetUpdate,
                      user: User = Depends(require_roles("administrator")),
                      db: Session = Depends(get_db)) -> dict[str, object]:
    if priority == "Critical" and payload.response_target_hours > 1:
        raise HTTPException(status_code=422, detail="Critical incidents require a response target of one hour")
    db.get(Organization, db.info["organization_id"], with_for_update=True)
    current = db.scalar(select(SLAPolicy).where(SLAPolicy.priority == priority)
                        .order_by(SLAPolicy.version.desc()).limit(1))
    if current is None:
        raise HTTPException(status_code=409, detail="Workspace policy is unavailable")
    if current.response_target_hours == payload.response_target_hours and current.active:
        return {"priority": priority, "response_target_hours": current.response_target_hours, "version": current.version}
    now = datetime.now(timezone.utc)
    current.active = False
    policy = SLAPolicy(priority=priority, version=current.version + 1,
                       response_target_hours=payload.response_target_hours,
                       resolution_target_hours=current.resolution_target_hours, timezone=current.timezone,
                       calendar_type=current.calendar_type, active=True, created_at=now)
    db.add(policy)
    db.add(AuditLog(actor_user_id=user.id, actor=user.full_name, action="SLA target updated",
                    details=f"{priority} version {policy.version}", created_at=now))
    db.commit()
    return {"priority": priority, "response_target_hours": policy.response_target_hours, "version": policy.version}


@app.get("/api/agents")
def agents(user: User = Depends(require_roles("support_agent", "support_manager", "administrator")), db: Session = Depends(get_db)) -> list[dict[str, object]]:
    result = []
    for agent in db.scalars(select(Agent).join(User).where(User.is_active.is_(True)).order_by(Agent.id)).all():
        account = db.get(User, agent.user_id)
        department = db.get(Department, agent.department_id)
        result.append({
            "id": agent.id,
            "name": account.full_name if account else "Unknown",
            "email": account.email if account else None,
            "department": department.name if department else None,
            "is_available": agent.is_available,
        })
    return result
