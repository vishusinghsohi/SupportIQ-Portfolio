from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.db import set_scope
from app.models.accounts import LEGACY_ORG_ID, Organization, Workspace
from app.models import (
    AIPrediction,
    Agent,
    Customer,
    Department,
    KnowledgeBaseDocument,
    ModelVersion,
    Role,
    SLAPolicy,
    SLAEvent,
    Ticket,
    TicketCategory,
    TicketStatusHistory,
    User,
    UserRole,
)
from app.services.time_service import utc_now
from app.services.triage import triage_engine


DEPARTMENTS = [
    "Technical Support",
    "Billing and Finance",
    "Incident Management",
    "Account Management",
    "Product Support",
]
ROLES = ["customer", "support_agent", "support_manager", "administrator"]
SLA_TARGETS = {"Critical": 1, "High": 4, "Medium": 12, "Low": 24}


def _get_or_create(db: Session, model, where: dict, values: dict):
    record = db.scalar(select(model).filter_by(**where))
    if record:
        return record
    record = model(**where, **values)
    db.add(record)
    db.flush()
    return record


def seed_reference_data(db: Session, *, organization_id: int = LEGACY_ORG_ID) -> None:
    demo = organization_id == LEGACY_ORG_ID and settings.seed_demo_data
    set_scope(db, organization_id)
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(32849010)"))
    now = utc_now()
    if organization_id == LEGACY_ORG_ID and not db.get(Organization, LEGACY_ORG_ID):
        db.add(Organization(id=LEGACY_ORG_ID, name="Local demonstration", legacy=True, created_at=now))
        db.flush()
        db.add(Workspace(organization_id=LEGACY_ORG_ID, slug="default", name="Demo workspace"))
    roles = {name: _get_or_create(db, Role, {"name": name}, {"created_at": now}) for name in ROLES} if demo else {}
    departments = {name: _get_or_create(db, Department, {"name": name}, {"created_at": now}) for name in DEPARTMENTS}

    categories = {
        name: _get_or_create(
            db,
            TicketCategory,
            {"name": name},
            {"department_id": departments.get(department).id if department in departments else None, "created_at": now},
        )
        for name, department in {
            "Security incident": "Incident Management",
            "Service outage": "Incident Management",
            "Billing question": "Billing and Finance",
            "Account management": "Account Management",
            "Product support": "Technical Support",
        }.items()
    }

    users = {}
    demo_users = [
        ("admin@supportiq-demo.com", "SupportIQ Administrator", "administrator"),
        ("manager@supportiq-demo.com", "SupportIQ Manager", "support_manager"),
        ("agent@supportiq-demo.com", "SupportIQ Agent", "support_agent"),
        ("customer@supportiq-demo.com", "Demo Customer", "customer"),
        ("customer2@supportiq-demo.com", "Second Demo Customer", "customer"),
    ]
    for email, name, role_name in demo_users if demo else []:
        user = _get_or_create(
            db,
            User,
            {"email": email},
            {
                "full_name": name,
                "password_hash": hash_password(settings.demo_password),
                "is_active": True,
                "created_at": now,
            },
        )
        users[email] = user
        existing_role = db.scalar(select(UserRole).where(UserRole.user_id == user.id, UserRole.role_id == roles[role_name].id))
        if not existing_role:
            db.add(UserRole(user_id=user.id, role_id=roles[role_name].id))

    agent_department_pairs = {
        "agent@supportiq-demo.com": "Technical Support",
        "manager@supportiq-demo.com": "Account Management",
        "admin@supportiq-demo.com": "Incident Management",
    }
    agents = {}
    for email, department_name in agent_department_pairs.items() if demo else []:
        agent = db.scalar(select(Agent).where(Agent.user_id == users[email].id))
        if not agent:
            agent = Agent(
                user_id=users[email].id,
                department_id=departments[department_name].id,
                is_available=True,
                created_at=now,
            )
            db.add(agent)
            db.flush()
        agents[users[email].full_name] = agent

    policies = {}
    for priority, hours in SLA_TARGETS.items():
        policy = db.scalar(select(SLAPolicy).where(SLAPolicy.priority == priority, SLAPolicy.version == 1))
        if not policy:
            policy = SLAPolicy(
                priority=priority,
                version=1,
                response_target_hours=hours,
                resolution_target_hours=None,
                timezone="UTC",
                calendar_type="24x7",
                active=True,
                created_at=now,
            )
            db.add(policy)
            db.flush()
        policies[priority] = policy

    for task, metrics in triage_engine.evaluation_metrics.items() if demo else ():
        existing_model = db.scalar(
            select(ModelVersion).where(
                ModelVersion.task == task,
                ModelVersion.version == triage_engine.version,
            )
        )
        if not existing_model:
            db.add(ModelVersion(
                name="SupportIQ TF-IDF baseline",
                version=triage_engine.version,
                task=task,
                artifact_uri=settings.model_artifact_path,
                metrics={"verified": True, **metrics},
                created_at=now,
            ))

    if demo:
        _seed_knowledge(db, now)
    if not demo or db.scalar(select(Ticket.id).limit(1)) is not None:
        return

    records = [
        ("SUP-1048", "Production workspace is down", "Our team cannot log in and the production workspace is unavailable for all users.", "Northstar Labs", "ops@northstar.example", "Email", 0.4, "Escalated", "Maya Chen"),
        ("SUP-1047", "Duplicate charge on annual invoice", "We were charged twice for the annual plan. Please review the invoice and confirm the refund process.", "Harbour Health", "finance@harbour.example", "Web", 1.3, "In Progress", "SupportIQ Agent"),
        ("SUP-1046", "How do I export an audit report?", "I need to export a monthly audit report for our compliance review.", "Cedar & Co.", "admin@cedar.example", "Chat", 2.2, "Assigned", "SupportIQ Manager"),
        ("SUP-1045", "API timeout after latest release", "Our nightly integration is timing out after the latest release. We need help checking the API logs.", "Peak Logistics", "dev@peak.example", "API", 3.1, "Human Review", None),
        ("SUP-1044", "Request to change plan seats", "Please add ten seats to our workspace before the new team starts next week.", "Maple Street Media", "it@maple.example", "Email", 4.2, "Resolved", "SupportIQ Agent"),
        ("SUP-1043", "Password reset email not arriving", "I requested a password reset twice but have not received an email. Can you help?", "Clearwater Retail", "support@clearwater.example", "Web", 5.5, "In Progress", "SupportIQ Agent"),
        ("SUP-1042", "Cancel renewal at end of term", "We want to cancel our renewal at the end of the current term and need confirmation.", "Lumen Studio", "owner@lumen.example", "Email", 6.0, "Assigned", "SupportIQ Manager"),
        ("SUP-1041", "Dashboard loading slowly", "The analytics dashboard takes more than a minute to load for our largest workspace.", "Atlas Works", "data@atlas.example", "Chat", 7.1, "AI Triaged", None),
        ("SUP-1040", "Refund status question", "Can you tell me when the approved refund will appear on our account?", "BrightPath", "billing@brightpath.example", "Web", 8.4, "Resolved", "SupportIQ Agent"),
        ("SUP-1039", "Webhook documentation clarification", "The webhook documentation is unclear about retries. Could you confirm the expected behavior?", "Orbit Travel", "engineering@orbit.example", "API", 9.2, "Closed", "SupportIQ Manager"),
        ("SUP-1038", "Security concern about unknown login", "We saw an unknown login and are worried that our account may be compromised.", "Summit Legal", "security@summit.example", "Email", 10.5, "Escalated", "SupportIQ Administrator"),
        ("SUP-1037", "Thank you for the quick help", "The new reporting workflow is working well. Thank you for the quick help.", "Pinecone Education", "ops@pinecone.example", "Chat", 11.4, "Closed", "SupportIQ Agent"),
    ]
    for public_id, subject, description, customer_name, customer_email, channel, age_hours, status, agent_name in records:
        created_at = now - timedelta(hours=age_hours)
        triage = triage_engine.predict(subject, description)
        customer = _get_or_create(
            db,
            Customer,
            {"email": customer_email.lower()},
            {"name": customer_name, "created_at": created_at},
        )
        department = departments.get(triage.department) or departments["Technical Support"]
        category = categories.get(triage.category) or categories["Product support"]
        assigned_agent = agents.get(agent_name)
        first_response_at = created_at + timedelta(minutes=38) if status not in {"New", "AI Triaged"} else None
        resolved_at = created_at + timedelta(hours=min(age_hours + 2.6, 18)) if status in {"Resolved", "Closed"} else None
        deadline = created_at + timedelta(hours=SLA_TARGETS[triage.priority])
        ticket = Ticket(
            public_id=public_id,
            customer_id=customer.id,
            department_id=department.id,
            category_id=category.id,
            assigned_agent_id=assigned_agent.id if assigned_agent else None,
            subject=subject,
            description=description,
            channel=channel,
            category=triage.category,
            priority=triage.priority,
            sentiment=triage.sentiment,
            status=status,
            confidence=triage.confidence,
            review_required=triage.review_required if status in {"AI Triaged", "Human Review"} else False,
            ai_source=triage.source,
            model_version=triage.model_version,
            first_response_at=first_response_at,
            resolved_at=resolved_at,
            closed_at=resolved_at if status == "Closed" else None,
            sla_policy_id=policies[triage.priority].id,
            sla_target_hours=SLA_TARGETS[triage.priority],
            sla_breached=now > deadline and status not in {"New", "AI Triaged"} and resolved_at is None,
            last_activity="Agent update recorded" if assigned_agent else "Awaiting human review",
            created_at=created_at,
            updated_at=now,
        )
        db.add(ticket)
        db.flush()
        for task, value, confidence in (
            ("category", triage.category, triage.confidence),
            ("priority", triage.priority, triage.confidence),
            ("sentiment", triage.sentiment, triage.confidence),
            ("department", triage.department, triage.confidence),
        ):
            db.add(AIPrediction(
                ticket_id=ticket.id,
                model_version=triage.model_version,
                source=triage.source,
                task=task,
                predicted_value=value,
                confidence=confidence,
                review_required=triage.review_required,
                policy_version="triage-policy-v1",
                created_at=created_at,
            ))
        db.add(TicketStatusHistory(
            ticket_id=ticket.id,
            from_status=None,
            to_status=status,
            actor_user_id=None,
            actor_label="seed-demo",
            reason="Documented synthetic demonstration record",
            created_at=created_at,
        ))
        if assigned_agent:
            db.add(SLAEvent(
                ticket_id=ticket.id,
                policy_id=policies[triage.priority].id,
                event_type="first_response",
                due_at=deadline,
                occurred_at=first_response_at,
                status="met" if first_response_at and first_response_at <= deadline else "open",
                created_at=created_at,
            ))

    db.commit()


def _seed_knowledge(db: Session, now) -> None:
    knowledge = [
        ("KB-001", "Incident response and status updates", "Operations", "Required steps for confirming an outage, communicating status and escalating critical incidents."),
        ("KB-002", "Billing adjustments and refund timelines", "Billing", "Approved refund paths, invoice correction rules and customer communication guidance."),
        ("KB-003", "Workspace access troubleshooting", "Technical Support", "Checklist for login, password reset, SSO and workspace access issues."),
        ("KB-004", "API reliability and webhook retries", "Developer Platform", "API timeout troubleshooting, retry expectations and escalation criteria for integration issues."),
    ]
    passages = {
        "KB-001": "Check whether several users or workspaces are affected. For widespread unavailability or suspected unauthorized access, open an incident and escalate to Incident Management. Share verified impact and the next update time only. Do not ask the customer to send passwords or secrets.",
        "KB-002": "For a suspected duplicate annual subscription charge, ask for the invoice number and transaction dates in the portal. Never request full payment card details. Billing and Finance verifies the duplicate payment before authorizing an adjustment. Explain that refund timing depends on the payment processor and avoid promising a date before confirmation.",
        "KB-003": "Ask the user to confirm the workspace URL and check spam for password reset messages. If the workspace uses single sign-on, ask an authorized workspace admin to verify identity provider access. Escalate widespread login failure to Incident Management and never ask for credentials.",
        "KB-004": "For API timeouts, collect request IDs and UTC timestamps without sharing access tokens. Use exponential backoff for transient failures and verify idempotency before retrying requests that change data. Escalate widespread repeated failures to Technical Support.",
    }
    for public_id, title, category, legacy_content in knowledge:
        document = db.scalar(select(KnowledgeBaseDocument).where(KnowledgeBaseDocument.public_id == public_id))
        content = passages[public_id]
        if document is None:
            db.add(KnowledgeBaseDocument(
                public_id=public_id,
                title=title,
                category=category,
                content=content,
                source_uri="SupportIQ fictional demonstration policy",
                fictional_demo=True,
                updated_at=now,
            ))
        elif document.fictional_demo and document.content == legacy_content:
            document.content = content
            document.updated_at = now
