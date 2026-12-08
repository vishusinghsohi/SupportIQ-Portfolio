import os
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api import accounts as account_api, dependencies
from app.core.config import settings
from app.core import rate_limit
from app.db import get_db, set_scope
from app.main import app, verify_database_boundary
from app.services import accounts
from app.services.release_migrate import GLOBAL_TABLES, TENANT_TABLES

TEST_URL = os.getenv("SUPPORTIQ_TEST_POSTGRES_URL")
QA_ROLE = "supportiq_beta_runtime_qa"
ORIGIN = "https://beta.example.com"
PASSWORD = "qa-only-strong-passphrase"


@pytest.fixture
def saas(monkeypatch):
    if not TEST_URL:
        pytest.skip("Set SUPPORTIQ_TEST_POSTGRES_URL for tenant RLS tests")
    assert make_url(TEST_URL).database.endswith(("_qa", "_test"))
    cwd = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=cwd, check=True,
                   env=os.environ | {"SUPPORTIQ_DATABASE_URL": TEST_URL, "SUPPORTIQ_AUTO_CREATE_SCHEMA": "false"})
    owner_engine = create_engine(TEST_URL)
    with owner_engine.begin() as db:
        db.exec_driver_sql(f"""DO $$ BEGIN
          IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{QA_ROLE}') THEN
            CREATE ROLE {QA_ROLE} NOLOGIN NOBYPASSRLS;
          END IF;
        END $$""")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA public, reporting TO {QA_ROLE}")
        allowed = ", ".join(f"public.{name}" for name in (*GLOBAL_TABLES, *TENANT_TABLES))
        db.exec_driver_sql(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {allowed} TO {QA_ROLE}")
        db.exec_driver_sql(f"GRANT SELECT, INSERT ON audit_logs TO {QA_ROLE}")
        db.exec_driver_sql(f"GRANT SELECT ON alembic_version, model_versions TO {QA_ROLE}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA reporting TO {QA_ROLE}")
        db.exec_driver_sql(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {QA_ROLE}")
    runtime = create_engine(TEST_URL, connect_args={"options": f"-c role={QA_ROLE}"})

    def use_db():
        with Session(runtime, autoflush=False, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = use_db
    production = replace(settings, environment="production", auth_enabled=True, auto_create_schema=False,
                         seed_demo_data=False, public_origin=ORIGIN, cors_origins=(ORIGIN,),
                         database_url=str(make_url(TEST_URL).set(query={"sslmode": "verify-full"})),
                         jwt_secret="isolated-test-signing-secret-32-bytes-minimum")
    for module in (account_api, dependencies, accounts):
        monkeypatch.setattr(module, "settings", production)
    monkeypatch.setattr(rate_limit, "limiter", rate_limit.RateLimiter())
    outbox = {}
    monkeypatch.setattr(accounts, "_send_email", lambda email, purpose, token: outbox.update({(email, purpose): token}))
    try:
        with Session(runtime) as db:
            verify_database_boundary(db)
        yield runtime, outbox
    finally:
        app.dependency_overrides.pop(get_db, None)
        runtime.dispose()
        owner_engine.dispose()


def register(client, outbox, email, name):
    assert client.post("/api/auth/register", json={"email": email, "name": name, "organization": name}).status_code == 202
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
    token = outbox[email, "register"]
    response = client.post("/api/auth/verify-email", json={"token": token, "password": PASSWORD})
    assert response.status_code == 204, response.text
    assert client.post("/api/auth/verify-email", json={"token": token, "password": PASSWORD}).status_code == 400
    return login(client, email)


def login(client, email, password=PASSWORD):
    login = client.post("/api/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    assert login.json()["access_token"] is None
    assert all(attr in login.headers["set-cookie"].lower() for attr in ("secure", "httponly", "samesite=strict"))
    return login.json()["user"]["organization_id"]


def test_bounded_self_service_and_customer_view(saas, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta
    from sqlalchemy import func, select, update
    from sqlalchemy.orm import sessionmaker
    from app.models.accounts import EmailAction, Membership, Workspace
    from app.services import self_service
    from app.services.time_service import utc_now

    runtime, outbox = saas
    config = replace(accounts.settings, portfolio_self_service=True, registration_enabled=True,
                     email_delivery_verified=True, smtp_host="smtp.example.com", smtp_sender="support@example.com",
                     smtp_username="portfolio-test", smtp_password="test-only-placeholder", semantic_search=False)
    for module in (account_api, accounts, dependencies, rate_limit, self_service):
        monkeypatch.setattr(module, "settings", config)
    monkeypatch.setattr(rate_limit, "SessionLocal", sessionmaker(runtime))
    instant = rate_limit.time()
    monkeypatch.setattr(rate_limit, "time", lambda: instant)
    monkeypatch.setattr(self_service, "WORKSPACE_LIMIT", 2)
    monkeypatch.setattr(self_service, "TICKET_LIMIT", 2)

    def client(number):
        return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=(f"192.0.2.{number}", 50000))

    email = "portfolio-registration@example.com"
    registration = {"email": email, "name": "Fictional reviewer", "organization": "Fictional invoices"}
    verify = {"password": PASSWORD}
    assert client(2).post("/api/auth/register", json=registration | {"role": "administrator"}).status_code == 422
    with ThreadPoolExecutor(max_workers=2) as tasks:
        registrations = list(tasks.map(lambda n: client(n).post("/api/auth/register", json=registration), (3, 4)))
    assert [response.status_code for response in registrations] == [202, 202]
    assert len(outbox) == 1
    token = outbox[email, "register"]
    assert client(5).post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
    with ThreadPoolExecutor(max_workers=2) as tasks:
        verifications = list(tasks.map(lambda n: client(n).post("/api/auth/verify-email", json=verify | {"token": token}), (5, 6)))
    assert sorted(response.status_code for response in verifications) == [204, 400]

    reviewer = client(7)
    organization = login(reviewer, email)
    identity = reviewer.get("/api/auth/me").json()
    assert identity["roles"] == ["support_agent"] and identity["portfolio_workspace"]
    assert identity["customer_email"] != email and identity["customer_email"].endswith("@example.com")
    assert reviewer.get("/api/organizations/members").status_code == 403
    assert reviewer.post("/api/organizations", json={"name": "Extra workspace"}).status_code == 403
    initial_ticket = reviewer.get("/api/tickets").json()[0]["id"]
    with Session(runtime) as db:
        assert db.get(Membership, (identity["id"], organization)).role == "support_agent"
        assert db.scalar(select(func.count()).select_from(Workspace).where(Workspace.organization_id == organization)) == 1

    stale = reviewer.cookies.get(accounts.SESSION_COOKIE)
    assert reviewer.post("/api/auth/portfolio-view", json={"view": "administrator"}).status_code == 422
    switch = reviewer.post("/api/auth/portfolio-view", json={"view": "customer"})
    assert switch.status_code == 200 and switch.json()["user"]["roles"] == ["customer"]
    assert client(8).get("/api/auth/me", headers={"Cookie": f"{accounts.SESSION_COOKIE}={stale}"}).status_code == 401
    assert reviewer.get("/api/audit-logs").status_code == 403
    assert reviewer.get(f"/api/tickets/{initial_ticket}").status_code == 200
    assert reviewer.post("/api/organizations/select", json={"organization_id": organization}).status_code == 403
    new_ticket = {"subject": "Fictional billing question", "description": "Please review this fictional invoice for duplication.",
                  "customer_email": identity["customer_email"], "customer_name": "Fictional customer"}
    assert reviewer.post("/api/tickets", json=new_ticket | {"customer_email": email}).status_code == 403
    with ThreadPoolExecutor(max_workers=2) as tasks:
        created = list(tasks.map(lambda _: reviewer.post("/api/tickets", json=new_ticket), range(2)))
    assert sorted(response.status_code for response in created) == [201, 409]
    unique_ticket = next(response.json()["id"] for response in created if response.status_code == 201)
    assert reviewer.post("/api/auth/portfolio-view", json={"view": "agent"}).json()["user"]["roles"] == ["support_agent"]
    ticket_path = f"/api/tickets/{initial_ticket}"
    review = {"action": "approve"}
    if reviewer.get(ticket_path).json()["priority_confirmation_required"]:
        review["priority"] = "Medium"
    result = reviewer.post(ticket_path + "/review", json=review)
    assert result.status_code == 200, result.text
    agents = reviewer.get("/api/agents").json()
    assert reviewer.post(ticket_path + "/assignment", json={"agent_id": agents[0]["id"]}).status_code == 200
    assert reviewer.patch(ticket_path + "/status", json={"status": "In Progress"}).status_code == 200
    draft = reviewer.post(ticket_path + "/response-draft").json()
    assert draft["provider"] == "retrieval-only-template" and draft["source_document_ids"]
    reply = f"/api/response-drafts/{draft['id']}"
    assert reviewer.post(reply + "/send").status_code == 409
    assert reviewer.post(reply + "/approve").status_code == 200
    before_update = reviewer.get(ticket_path).json()
    assert reviewer.post(ticket_path + "/comments", json={
        "body": "Internal note about webhook delivery failures.", "visibility": "internal",
    }).status_code == 201
    assert reviewer.get(ticket_path).json()["review_required"] is False
    assert reviewer.post("/api/auth/portfolio-view", json={"view": "customer"}).status_code == 200
    assert reviewer.post(ticket_path + "/comments", json={
        "body": "Password reset email is missing; I cannot log in to check the invoice.", "visibility": "public",
    }).status_code == 201
    assert reviewer.post("/api/auth/portfolio-view", json={"view": "agent"}).status_code == 200
    assert reviewer.post(reply + "/send").status_code == 409
    updated = reviewer.get(ticket_path).json()
    assert updated["review_required"] is True
    for field in ("priority", "sla_target_hours", "sla_due_at"):
        assert updated[field] == before_update[field]
    drafts = reviewer.get(ticket_path + "/response-drafts").json()
    assert next(item for item in drafts if item["id"] == draft["id"])["approval_status"] == "stale"
    renewed_review = {"action": "approve"}
    if reviewer.get(ticket_path).json()["priority_confirmation_required"]:
        renewed_review["priority"] = "Medium"
    result = reviewer.post(ticket_path + "/review", json=renewed_review)
    assert result.status_code == 200, result.text
    assert reviewer.patch(ticket_path + "/status", json={"status": "In Progress"}).status_code == 200
    new_draft = reviewer.post(ticket_path + "/response-draft").json()
    assert "KB-PORTFOLIO-LOGIN" in new_draft["source_document_ids"]
    from app.models import Ticket
    from app.services.conversation_context import conversation_text

    with Session(runtime) as db:
        set_scope(db, organization)
        ticket = db.scalar(select(Ticket).where(Ticket.public_id == initial_ticket))
        context = conversation_text(db, ticket)
        assert "Password reset email is missing" in context
        assert "Internal note about webhook delivery failures" not in context
    fresh_reply = f"/api/response-drafts/{new_draft['id']}"
    assert reviewer.post(fresh_reply + "/approve").status_code == 200
    assert reviewer.post(fresh_reply + "/send").status_code == 200
    assert reviewer.patch(ticket_path + "/status", json={"status": "Resolved"}).status_code == 200
    assert reviewer.get("/api/dashboard").json()["resolved_tickets"] == 1
    assert reviewer.post("/api/auth/portfolio-view", json={"view": "customer"}).status_code == 200
    assert reviewer.post(ticket_path + "/feedback", json={"rating": 5}).status_code == 201

    for n in (9, 10):
        other_email = f"portfolio-other-{n}@example.com"
        assert client(n).post("/api/auth/register", json=registration | {"email": other_email}).status_code == 202
    with ThreadPoolExecutor(max_workers=2) as tasks:
        final = list(tasks.map(lambda n: client(n).post("/api/auth/verify-email", json=verify | {
            "token": outbox[f"portfolio-other-{n}@example.com", "register"]}), (9, 10)))
    assert sorted(response.status_code for response in final) == [204, 429]
    other_id = (9, 10)[next(i for i, response in enumerate(final) if response.status_code == 204)]
    outsider = client(11)
    login(outsider, f"portfolio-other-{other_id}@example.com")
    assert outsider.get(f"/api/tickets/{unique_ticket}").status_code == 404
    assert outsider.get(f"/api/tickets/{initial_ticket}").json()["customer_email"] != identity["customer_email"]

    assert client(12).post("/api/auth/password-reset", json={"email": email}).status_code == 202
    reset = outbox[email, "reset"]
    replacement = "different fictional passphrase"
    assert client(12).post("/api/auth/password-reset/confirm", json={"token": reset, "password": replacement}).status_code == 204
    assert client(12).post("/api/auth/password-reset/confirm", json=verify | {"token": reset}).status_code == 400
    assert reviewer.get("/api/auth/me").status_code == 401
    assert client(13).post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
    login(client(13), email, password=replacement)

    limited = client(14)
    for _ in range(3):
        assert limited.post("/api/auth/register", json=registration).status_code == 202
    assert limited.post("/api/auth/register", json=registration).status_code == 429
    losing_email = f"portfolio-other-{19 - other_id}@example.com"
    with Session(runtime) as db, db.begin():
        db.execute(update(EmailAction).where(EmailAction.email == losing_email).values(expires_at=utc_now() - timedelta(seconds=1)))
    assert client(15).post("/api/auth/verify-email", json=verify | {"token": outbox[losing_email, "register"]}).status_code == 400
    with Session(runtime) as db, db.begin():
        self_service.purge_expired_actions(db)
        assert db.scalar(select(EmailAction).where(EmailAction.email == losing_email)) is None


def test_portfolio_invite_redeem_isolated_and_revocable(saas, monkeypatch):
    from app.services import portfolio_access

    engine, _ = saas
    portfolio = replace(accounts.settings, registration_enabled=False, semantic_search=False)
    monkeypatch.setattr(portfolio_access, "settings", portfolio)
    monkeypatch.setattr(account_api, "settings", portfolio)
    with Session(engine) as db, db.begin():
        grant, links = portfolio_access.issue(db)
    with Session(engine) as db, db.begin():
        other_grant, other_links = portfolio_access.issue(db)

    def enter(link, name):
        client = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
        _, email, url = link
        payload = {"token": url.split("#invite=")[1], "password": PASSWORD, "name": name}
        assert client.post("/api/auth/invitations/accept", json=payload).status_code == 204
        assert client.post("/api/auth/invitations/accept", json=payload).status_code == 400
        return client, login(client, email)

    staff, staff_workspace = enter(links[0], "Fictional reviewer")
    customer, customer_workspace = enter(links[1], "Fictional customer")
    other, other_workspace = enter(other_links[0], "Other fictional reviewer")
    assert staff_workspace == customer_workspace and staff_workspace != other_workspace
    assert staff.get("/api/auth/me").json()["roles"] == ["support_manager"]
    assert customer.get("/api/auth/me").json()["roles"] == ["customer"]
    assert len(staff.get("/api/tickets").json()) == 1
    assert len(customer.get("/api/tickets").json()) == 1
    assert staff.post("/api/organizations/select", json={"organization_id": other_workspace}).status_code == 403
    assert staff.post("/api/organizations/invitations", json={"email": "blocked@example.com", "role": "administrator"}).status_code == 403
    assert staff.post("/api/auth/register", json={"email": "blocked@example.com", "name": "Blocked", "organization": "Blocked"}).status_code == 403
    assert staff.post("/api/knowledge-base", json={
        "title": "Private reviewer workspace guidance", "category": "Billing",
        "content": "Only the current reviewer and authorized staff may view this fictional article.",
    }).status_code == 201
    from app.services.portfolio_knowledge import PORTFOLIO_POLICIES
    other_docs = other.get("/api/knowledge-base").json()
    assert len(other_docs) == len(PORTFOLIO_POLICIES)
    assert all(doc["title"] != "Private reviewer workspace guidance" for doc in other_docs)

    with Session(engine) as db, db.begin():
        portfolio_access.revoke(db, grant)
    assert staff.get("/api/auth/me").status_code == 401
    assert customer.get("/api/auth/me").status_code == 401
    assert other.get("/api/auth/me").status_code == 200
    with Session(engine) as db, db.begin():
        portfolio_access.revoke(db, other_grant)
    inactive = {"token": other_links[1][2].split("#invite=")[1], "password": PASSWORD, "name": "Fictional late reviewer"}
    assert other.post("/api/auth/invitations/accept", json=inactive).status_code == 400


def test_priority_monitor_is_scoped_and_retries_failed_delivery(saas, monkeypatch):
    from datetime import timedelta
    from fastapi import HTTPException
    from sqlalchemy import select
    from app.models import AuditLog
    from app.services import priority_review, ticket_service
    from app.services.time_service import utc_now

    engine, outbox = saas
    monkeypatch.setattr(ticket_service, "settings", accounts.settings)
    alpha = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    bravo = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    suffix = uuid4().hex[:8]
    alpha_id = register(alpha, outbox, f"monitor-a-{suffix}@example.com", "Priority QA A")
    bravo_id = register(bravo, outbox, f"monitor-b-{suffix}@example.com", "Priority QA B")
    details = {"customer_name": "QA requester", "customer_email": "queue@example.com"}
    critical = alpha.post("/api/tickets", json=details | {
        "subject": "Company-wide disruption", "description": "Every branch is blocked from submitting requests.",
    }).json()
    standard = bravo.post("/api/tickets", json=details | {
        "subject": "Private Bravo billing ticket", "description": "Can we change the billing display name?",
    }).json()
    assert critical["priority"] == "Critical"
    assert standard["priority"] == "High"
    assert len(alpha.get("/api/tickets", params={"review_required": True}).json()) == 1
    assert alpha.get("/api/tickets", params={"review_required": False}).json() == []

    messages = []

    def capture(email, subject, body):
        messages.append((email, subject, body))

    def temporarily_unavailable(*_):
        raise HTTPException(status_code=503)

    recipient = "ops@example.com"
    as_of = utc_now() + timedelta(minutes=8)
    monkeypatch.setattr(priority_review, "send_service_email", temporarily_unavailable)
    with pytest.raises(HTTPException), Session(engine) as db, db.begin():
        set_scope(db, alpha_id)
        priority_review.alert_overdue(db, recipient, as_of)

    monkeypatch.setattr(priority_review, "send_service_email", capture)
    with Session(engine) as db, db.begin():
        set_scope(db, alpha_id)
        assert priority_review.alert_overdue(db, recipient, as_of) == 1
    with Session(engine) as db, db.begin():
        set_scope(db, alpha_id)
        assert priority_review.alert_overdue(db, recipient, as_of) == 0
    with Session(engine) as db, db.begin():
        set_scope(db, bravo_id)
        assert priority_review.alert_overdue(db, recipient, as_of) == 0
        assert db.scalar(select(AuditLog).where(AuditLog.action == priority_review.ALERT_ACTION)) is None
        assert priority_review.alert_overdue(db, recipient, as_of + timedelta(minutes=10)) == 1
    assert len(messages) == 2
    assert all(message[0] == recipient and "queue@example.com" not in message[2] for message in messages)


@pytest.mark.skipif(os.getenv("SUPPORTIQ_TEST_EMBEDDINGS") != "1", reason="Requires MiniLM")
def test_portfolio_backfill_rebuilds_vectors_in_place(saas, monkeypatch):
    from sqlalchemy import select
    from app.models import KnowledgeBaseDocument
    from app.services import portfolio_access
    from app.services.portfolio_backfill import backfill_organization, portfolio_organizations
    from app.services.portfolio_knowledge import PORTFOLIO_POLICIES
    from app.services.semantic_search import semantic_sources
    from app.services.time_service import utc_now

    runtime, _ = saas
    monkeypatch.setattr(portfolio_access, "settings", replace(accounts.settings, semantic_search=False))

    def create_older_workspace(name, *, portfolio=False):
        with Session(runtime) as db, db.begin():
            user = accounts.create_user(db, f"{uuid4().hex}@example.com", "QA owner", PASSWORD)
            return accounts.create_workspace(db, name, user.id, portfolio=portfolio).id

    target = create_older_workspace("Older self-service portfolio", portfolio=True)
    other = create_older_workspace("Second older portfolio", portfolio=True)
    ordinary = create_older_workspace("Portfolio review 0000000000000000")
    with Session(runtime) as db, db.begin():
        portfolio_access.issue(db)
        invited = db.info["organization_id"]
    with Session(runtime) as db, db.begin():
        set_scope(db, target)
        article = KnowledgeBaseDocument(
            public_id="KB-PORTFOLIO-BILLING", title="Customized billing", category="Billing",
            content="Existing workspace guidance on duplicate invoices.", fictional_demo=False, updated_at=utc_now(),
        )
        db.add(article)
        db.flush()
        original_id = article.id

    with Session(runtime) as db:
        eligible = portfolio_organizations(db)
        assert {target, other, invited}.issubset(eligible)
        assert ordinary not in eligible and 1 not in eligible
        for organization_id in (1, ordinary):
            with pytest.raises(ValueError):
                backfill_organization(db, organization_id)

    for expected in (14, 0):
        with Session(runtime) as db, db.begin():
            assert backfill_organization(db, target) == (expected, len(PORTFOLIO_POLICIES))
            assert db.get(KnowledgeBaseDocument, original_id).title == "Customized billing"
            vector_ids = db.scalars(text("SELECT id FROM document_embeddings ORDER BY id")).all()
            assert len(vector_ids) == len(PORTFOLIO_POLICIES)
            if expected:
                first_ids = vector_ids
            else:
                assert vector_ids == first_ids
            sources = semantic_sources(db, "My password reset email never arrived, so I cannot log in.")
            assert "KB-PORTFOLIO-LOGIN" in {source.public_id for source in sources}

    with Session(runtime) as db:
        set_scope(db, other)
        assert db.scalars(select(KnowledgeBaseDocument.id)).all() == []
        assert db.scalars(text("SELECT id FROM document_embeddings")).all() == []


def test_tenant_boundary_auth_and_workflow(saas):
    engine, outbox = saas
    alpha = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    bravo = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    suffix = uuid4().hex[:8]
    alpha_email, bravo_email = f"alpha-{suffix}@example.com", f"bravo-{suffix}@example.com"
    alpha_id = register(alpha, outbox, alpha_email, "Alpha QA")
    bravo_id = register(bravo, outbox, bravo_email, "Bravo QA")
    assert alpha.get('/api/dashboard').json()['total_tickets'] == 0
    assert alpha.post('/api/departments', json={'name': 'Onboarding QA'}).status_code == 201
    assert alpha.post('/api/departments', json={'name': 'Onboarding QA'}).status_code == 409
    assert 'Onboarding QA' not in {item['name'] for item in bravo.get('/api/departments').json()}
    assert alpha.put('/api/policy/sla/High', json={'response_target_hours': 6}).json()['version'] == 2
    assert bravo.get('/api/policy').json()['sla']['High'] == 4
    assert alpha.put('/api/policy/sla/Critical', json={'response_target_hours': 2}).status_code == 422
    assert alpha_id != bravo_id
    assert alpha.post("/api/organizations/select", json={"organization_id": bravo_id}).status_code == 403
    assert alpha.post("/api/organizations", headers={"Origin": "https://untrusted.example"},
                      json={"name": "Unexpected"}).status_code == 403

    shared_customer = {"customer_name": "Same customer email", "customer_email": "shared@example.com"}
    b = bravo.post("/api/tickets", json=shared_customer | {"subject": "Private Bravo annual invoice",
        "description": "Our annual invoice has a duplicate payment and needs review."})
    assert b.status_code == 201, b.text
    a = alpha.post("/api/tickets", json=shared_customer | {"subject": "Alpha billing invoice",
        "description": "Our billing team needs help with a duplicate annual subscription charge."})
    assert a.status_code == 201, a.text
    assert a.json()["id"] == b.json()["id"]  # display IDs are scoped
    ticket_id = a.json()["id"]

    doc = {"title": "Alpha annual billing invoice", "category": "Billing",
           "content": "A duplicate invoice is reviewed by the billing team. Ask for the related invoice number."}
    assert alpha.post("/api/knowledge-base", json=doc).status_code == 201
    assert bravo.get("/api/knowledge-base").json() == []
    assert alpha.get(f"/api/tickets/{ticket_id}").json()["subject"].startswith("Alpha")
    draft = alpha.post(f"/api/tickets/{ticket_id}/response-draft").json()
    assert draft["source_document_ids"]
    assert bravo.post(f"/api/response-drafts/{draft['id']}/approve").status_code == 404
    assert bravo.get(f"/api/tickets/{ticket_id}/response-drafts").json() == []
    assert alpha.post(f"/api/response-drafts/{draft['id']}/approve").status_code == 200
    assert alpha.post(f"/api/response-drafts/{draft['id']}/send").status_code == 200
    assert bravo.get(f"/api/tickets/{ticket_id}/comments").json() == []
    assert alpha.get("/api/dashboard").json()["total_tickets"] == 1
    assert bravo.get("/api/dashboard").json()["total_tickets"] == 1
    assert "Knowledge article added" not in [log["action"] for log in bravo.get("/api/audit-logs").json()]

    with Session(engine) as db:
        assert db.scalar(text("SELECT count(*) FROM tickets")) == 0
        set_scope(db, alpha_id)
        assert db.scalar(text("SELECT count(*) FROM reporting.fact_ticket")) == 1
        db.commit()
        assert db.scalar(text("SELECT count(*) FROM tickets")) == 1
    with Session(engine) as db:
        set_scope(db, bravo_id)
        bravo_department = db.scalar(text("SELECT id FROM departments LIMIT 1"))
    with Session(engine) as db:
        set_scope(db, alpha_id)
        db.execute(text("UPDATE tickets SET department_id=:department"), {"department": bravo_department})
        with pytest.raises(IntegrityError):
            db.commit()

    enemy_cookie = alpha.cookies.get(accounts.SESSION_COOKIE)
    assert alpha.post("/api/auth/logout").status_code == 204
    assert alpha.get("/api/auth/me", headers={"Authorization": f"Bearer {enemy_cookie}"}).status_code == 401


def test_shared_database_rate_limit(saas, monkeypatch):
    engine, _ = saas
    monkeypatch.setattr(rate_limit, "SessionLocal", sessionmaker(bind=engine))
    source = uuid4().hex
    assert rate_limit._shared_check(source, "login", 2) is None
    assert rate_limit._shared_check(source, "login", 2) is None
    assert 0 < rate_limit._shared_check(source, "login", 2) <= 60


def test_invitation_rotation_and_account_erasure(saas):
    _, outbox = saas
    admin = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    employee = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    suffix = uuid4().hex[:8]
    owner_email, employee_email = f"owner-{suffix}@example.com", f"employee-{suffix}@example.com"
    scope = register(admin, outbox, owner_email, "Invitation QA")
    assert admin.request("DELETE", "/api/auth/account", json={"password": PASSWORD}).status_code == 409
    assert admin.post("/api/organizations/invitations", json={"email": employee_email, "role": "support_agent"}).status_code == 202
    invite = outbox[employee_email, "invite"]
    accept = {"token": invite, "name": "Invited agent", "password": PASSWORD}
    assert employee.post("/api/auth/invitations/accept", json=accept).status_code == 204
    assert employee.post("/api/auth/invitations/accept", json=accept).status_code == 400
    assert login(employee, employee_email) == scope
    assert employee.post("/api/organizations/invitations", json={"email": owner_email, "role": "administrator"}).status_code == 403
    old_token = employee.cookies.get(accounts.SESSION_COOKIE)
    assert employee.post("/api/auth/password-reset", json={"email": employee_email}).status_code == 202
    recovery = outbox[employee_email, "reset"]
    new_password = "replacement-qa-password"
    assert employee.post("/api/auth/password-reset/confirm", json={"token": recovery, "password": new_password}).status_code == 204
    assert employee.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 401
    assert login(employee, employee_email, new_password) == scope
    assert employee.request("DELETE", "/api/auth/account", json={"password": new_password}).status_code == 204
    assert employee.post("/api/auth/login", json={"email": employee_email, "password": new_password}).status_code == 401
