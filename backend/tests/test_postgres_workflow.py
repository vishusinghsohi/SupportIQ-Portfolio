"""Use a dedicated PostgreSQL QA database with Alembic and bearer authentication."""

from dataclasses import replace
from datetime import datetime, timedelta
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.api import dependencies
from app.core.config import settings
from app.db import get_db
from app.main import app
from app.models import SLAEvent, Ticket
from app.services import response_assistant as rag
from app.services.semantic_search import index_documents, semantic_sources
from app.services.seed import seed_reference_data

TEST_URL = os.getenv("SUPPORTIQ_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not TEST_URL, reason="Set SUPPORTIQ_TEST_POSTGRES_URL for a dedicated QA database")


@pytest.fixture
def pg(monkeypatch):
    assert make_url(TEST_URL).database.endswith(("_qa", "_test")), "Use a dedicated QA database"
    env = os.environ | {"SUPPORTIQ_DATABASE_URL": TEST_URL, "SUPPORTIQ_AUTO_CREATE_SCHEMA": "false"}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=Path(__file__).resolve().parents[1], env=env, check=True)
    engine = create_engine(TEST_URL)

    def use_db():
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = use_db
    monkeypatch.setattr(dependencies, "settings", replace(settings, auth_enabled=True))
    with Session(engine) as db:
        seed_reference_data(db)
    try:
        yield TestClient(app), engine
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def login(client, account):
    response = client.post("/api/auth/login", json={"email": f"{account}@supportiq-demo.com",
                                                   "password": settings.demo_password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_authenticated_postgres_workflow_and_reporting(pg):
    client, engine = pg
    owner = login(client, "customer")
    other = login(client, "customer2")
    agent = login(client, "agent")
    manager = login(client, "manager")
    admin = login(client, "admin")
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/dashboard", headers={"Authorization": "Bearer invalid"}).status_code == 401
    for headers in (agent, manager, admin):
        assert client.get("/api/agents", headers=headers).status_code == 200
        assert client.get("/api/audit-logs", headers=headers).status_code == 200

    payload = {"subject": f"Duplicate charge on subscription {uuid4().hex[:8]}",
               "description": "The invoice shows a duplicate annual billing charge. Please confirm the refund process.",
               "customer_name": "QA customer", "customer_email": "customer@supportiq-demo.com"}
    assert client.post("/api/tickets", json=payload, headers=other).status_code == 403
    created = client.post("/api/tickets", json=payload, headers=owner)
    assert created.status_code == 201, created.text
    info = created.json()
    ticket_id = info["id"]
    base = f"/api/tickets/{ticket_id}"
    for suffix in ("", "/history", "/comments", "/feedback"):
        assert client.get(base + suffix, headers=other).status_code == 403
    assert client.get("/api/tickets", params={"limit": 1}, headers=owner).json()[0]["id"] == ticket_id
    assert all(ticket["id"] != ticket_id for ticket in client.get("/api/tickets", headers=other).json())
    for route in ("/api/audit-logs", "/api/agents", "/api/policy", base + "/response-drafts"):
        assert client.get(route, headers=owner).status_code == 403
    for suffix, payload in (("/review", {"action": "approve"}), ("/assignment", {"agent_id": 1}), ("/response-draft", {})):
        assert client.post(base + suffix, headers=owner, json=payload).status_code == 403
    assert client.patch(base + "/status", headers=owner, json={"status": "Assigned"}).status_code == 403
    assert client.post(base + "/comments", headers=owner, json={"visibility": "internal", "body": "no"}).status_code == 403
    assert client.post(base + "/comments", headers=owner, json={"body": "Order details added."}).status_code == 201
    assert client.post(base + "/feedback", headers=owner, json={"rating": 4}).status_code == 409

    assert client.post(base + "/review", headers=agent, json={"action": "approve"}).status_code == 200
    available = next(item for item in client.get("/api/agents", headers=agent).json() if item["is_available"])
    assigned = client.post(base + "/assignment", headers=agent, json={"agent_id": available["id"]})
    assert assigned.status_code == 200 and assigned.json()["department"] == "Billing and Finance"
    assert client.patch(base + "/status", headers=agent, json={"status": "In Progress"}).json()["first_response_at"] is None
    assert client.post(base + "/comments", headers=agent, json={"visibility": "internal", "body": "Private QA note"}).status_code == 201
    draft = client.post(base + "/response-draft", headers=agent).json()
    draft_route = f"/api/response-drafts/{draft['id']}"
    assert client.post(draft_route + "/send", headers=agent).status_code == 409
    assert client.post(draft_route + "/approve", headers=owner).status_code == 403
    assert client.post(draft_route + "/approve", headers=agent).status_code == 200
    assert len(client.get(base + "/comments", headers=owner).json()) == 1
    assert client.post(draft_route + "/send", headers=agent).json()["approval_status"] == "sent"
    assert client.post(draft_route + "/send", headers=agent).status_code == 200
    comments = client.get(base + "/comments", headers=owner).json()
    assert len(comments) == 2 and all(comment["visibility"] == "public" for comment in comments)
    assert client.patch(base + "/status", headers=agent, json={"status": "Resolved"}).status_code == 200
    assert client.post(base + "/feedback", headers=agent, json={"rating": 5}).status_code == 403
    assert client.post(base + "/feedback", headers=other, json={"rating": 5}).status_code == 403
    assert client.post(base + "/feedback", headers=owner, json={"rating": 5, "comment": "Resolved quickly."}).status_code == 201
    assert client.post(base + "/feedback", headers=owner, json={"rating": 5}).status_code == 409

    engine.dispose()
    assert client.get(base, headers=owner).json()["status"] == "Resolved"
    assert client.get(base + "/feedback", headers=agent).json()["rating"] == 5
    dashboard = client.get("/api/dashboard", headers=manager).json()
    with Session(engine) as db:
        ticket = db.scalar(select(Ticket).where(Ticket.public_id == ticket_id))
        event = db.scalar(select(SLAEvent).where(SLAEvent.ticket_id == ticket.id))
        assert event.status == "met" and event.occurred_at == ticket.first_response_at
        rows = db.execute(text("""
            SELECT COUNT(*), COUNT(*) FILTER (WHERE is_resolved), COUNT(*) FILTER (WHERE is_critical),
                   COUNT(*) FILTER (WHERE sla_breached), COUNT(*) FILTER (WHERE has_response OR sla_breached)
            FROM reporting.fact_ticket
        """)).one()
        total, resolved, critical, breached, measured = rows
        assert (total, total - resolved, resolved, critical) == (
            dashboard["total_tickets"], dashboard["open_tickets"], dashboard["resolved_tickets"], dashboard["critical_tickets"],
        )
        assert dashboard["sla_breach_rate"] == round(100 * breached / measured, 1)
        assert db.scalar(text("SELECT SUM(ticket_count) FROM analytics.daily_ticket_volume")) == total
        assert db.scalar(text("SELECT SUM(ticket_count) FROM analytics.department_workload")) == total
        assert db.scalar(text("SELECT breached_tickets FROM analytics.sla_performance")) == breached
        for schema in ("analytics", "reporting"):
            views = db.scalars(text("SELECT table_name FROM information_schema.views WHERE table_schema = :name"),
                               {"name": schema}).all()
            assert len(views) >= 10
            for view in views:
                assert db.scalar(text(f"SELECT COUNT(*) FROM {schema}.{view}")) >= 0


def test_critical_sla_and_review_gate(pg):
    client, engine = pg
    agent = login(client, "agent")
    data = client.post("/api/tickets", headers=agent, json={
        "subject": "Confirmed ransomware incident", "description": "Customer reported unauthorized access and data loss.",
        "customer_email": "incident@example.com", "customer_name": "QA incident",
    }).json()
    assert (data["priority"], data["department"], data["status"], data["sla_target_hours"]) == (
        "Critical", "Incident Management", "Escalated", 1,
    )
    base = f"/api/tickets/{data['id']}"
    assert client.patch(base + "/status", headers=agent, json={"status": "In Progress"}).status_code == 409
    assert client.post(base + "/review", headers=agent, json={"action": "override", "priority": "Low",
                                                           "note": "Attempted downgrade"}).status_code == 409
    with engine.begin() as db:
        db.execute(text("UPDATE tickets SET created_at = now() - interval '2 hours' WHERE public_id = :id"), {"id": data["id"]})
        db.execute(text("""UPDATE sla_events SET due_at = now() - interval '1 hour'
                           WHERE ticket_id = (SELECT id FROM tickets WHERE public_id = :id)"""), {"id": data["id"]})
    assert client.get(base, headers=agent).json()["sla_breached"]
    assert client.post(base + "/comments", headers=agent, json={"body": "Incident lead is investigating."}).status_code == 201
    with Session(engine) as db:
        assert db.scalar(text("""SELECT event_status FROM reporting.fact_sla_event s
                                 JOIN reporting.fact_ticket t USING (ticket_key) WHERE t.ticket_reference = :id"""),
                         {"id": data["id"]}) == "breached"


def test_production_requires_explicit_priority_before_assignment_or_reply(pg, monkeypatch):
    from types import SimpleNamespace

    from app.services import ticket_service

    client, _ = pg
    monkeypatch.setattr(ticket_service, "settings", SimpleNamespace(environment="production"))
    agent = login(client, "agent")
    owner = login(client, "customer")
    created = client.post("/api/tickets", headers=owner, json={
        "subject": "Unclear issue reported by phone",
        "description": "Our supervisor requested an urgent follow-up. Details are not yet available.",
        "customer_email": "customer@supportiq-demo.com", "customer_name": "QA customer",
    })
    assert created.status_code == 201
    item = created.json()
    assert item["priority"] == "High" and item["priority_confirmation_required"]
    assert datetime.fromisoformat(item["priority_review_due_at"]) - datetime.fromisoformat(item["created_at"]) == timedelta(minutes=15)
    assert item["recommended_priority"] and item["department"] == "Unassigned"
    base = f"/api/tickets/{item['id']}"
    assert client.post(base + "/review", headers=owner, json={"action": "approve", "priority": "Low"}).status_code == 403
    assert client.post(base + "/review", headers=agent, json={"action": "approve"}).status_code == 422
    assert client.patch(base + "/status", headers=agent, json={"status": "Assigned"}).status_code == 409
    assert client.post(base + "/comments", headers=agent, json={"body": "Reply before confirming"}).status_code == 409
    confirmed = client.post(base + "/review", headers=agent, json={"action": "approve", "priority": "Critical"})
    assert confirmed.status_code == 200
    item = confirmed.json()
    assert not item["priority_confirmation_required"]
    assert item["priority_review_due_at"] is None
    assert (item["priority"], item["department"], item["sla_target_hours"]) == ("Critical", "Incident Management", 1)
    assert client.post(base + "/comments", headers=agent, json={"body": "Reply after confirming"}).status_code == 201


@pytest.mark.skipif(os.getenv("SUPPORTIQ_TEST_EMBEDDINGS") != "1", reason="Requires cached MiniLM model")
def test_minilm_vectors_and_cosine_search(pg, monkeypatch):
    client, engine = pg
    with Session(engine) as db:
        assert index_documents(db) >= 4
        db.commit()
        result = semantic_sources(db, "I paid twice on my yearly subscription. How do I correct the duplicate invoice?")
        assert result[0].public_id == "KB-002"
        assert semantic_sources(db, "How far away is Jupiter from Saturn?") == []
        assert index_documents(db) >= 4
        db.commit()
        assert db.scalar(text("SELECT MIN(vector_dims(semantic_embedding)) FROM document_embeddings")) == 384
        assert db.scalar(text("SELECT COUNT(*) FROM document_embeddings WHERE semantic_embedding IS NOT NULL")) == 4

    monkeypatch.setattr(rag, "settings", replace(settings, semantic_search=True, rag_provider="ollama",
                                                  rag_model="integration-model"))
    def generate(_question, sources):
        assert any(source.public_id == "KB-002" for source in sources)
        return '{"body":"Please confirm the invoice number and transaction dates.","citations":["KB-002"]}'

    monkeypatch.setattr(rag, "_generate", generate)
    agent = login(client, "agent")
    draft = client.post("/api/tickets/SUP-1047/response-draft", headers=agent).json()
    assert draft["provider"] == "ollama" and draft["source_document_ids"] == ["KB-002"]
    path = f"/api/response-drafts/{draft['id']}"
    assert client.post(path + "/send", headers=agent).status_code == 409
    assert client.post(path + "/approve", headers=agent).json()["approval_status"] == "approved"
    assert client.post(path + "/send", headers=agent).json()["approval_status"] == "sent"
