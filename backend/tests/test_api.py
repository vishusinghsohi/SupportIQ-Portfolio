from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


client = TestClient(app)


def test_health_reports_local_fallback() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["ai_mode"] == "rule-based fallback"
    assert response.json()["database"] == "ok"


def test_dashboard_is_calculated_from_seed_data() -> None:
    response = client.get("/api/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["total_tickets"] == 12
    assert body["open_tickets"] + body["resolved_tickets"] == body["total_tickets"]
    assert body["classification_accuracy"] is None
    assert body["verified_label_count"] == 0


def test_ticket_search_and_priority_filter() -> None:
    response = client.get("/api/tickets", params={"search": "invoice", "priority": "Medium"})
    assert response.status_code == 200
    tickets = response.json()
    assert len(tickets) == 1
    assert tickets[0]["id"] == "SUP-1047"


def test_ticket_list_supports_pagination() -> None:
    response = client.get("/api/tickets", params={"limit": 2, "offset": 1})
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_create_ticket_requires_review_for_low_confidence() -> None:
    response = client.post(
        "/api/tickets",
        json={
            "subject": "New SSO troubleshooting question",
            "description": "Our team needs help understanding the SSO setup steps for a new workspace.",
            "customer_name": "Demo Customer",
            "customer_email": "demo@example.com",
            "channel": "Web",
        },
    )
    assert response.status_code == 201
    ticket = response.json()
    assert ticket["ai_source"] == "rule-based fallback"
    assert ticket["review_required"] is True
    assert ticket["status"] == "Human Review"


def test_review_records_a_human_override() -> None:
    response = client.post(
        "/api/tickets/SUP-1045/review",
        json={
            "action": "override",
            "priority": "Critical",
            "department": "Incident Management",
            "note": "Integration failure impacts a launch window.",
        },
    )
    assert response.status_code == 200
    ticket = response.json()
    assert ticket["priority"] == "Critical"
    assert ticket["department"] == "Incident Management"
    assert ticket["review_required"] is False


def test_demo_login_returns_bearer_token() -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": "admin@supportiq-demo.com", "password": "ChangeMe_LocalOnly"},
    )
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert "administrator" in response.json()["user"]["roles"]


def test_customer_cannot_access_another_customers_ticket() -> None:
    original = settings.auth_enabled
    object.__setattr__(settings, "auth_enabled", True)
    try:
        login = client.post(
            "/api/auth/login",
            json={"email": "customer@supportiq-demo.com", "password": "ChangeMe_LocalOnly"},
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
        response = client.get("/api/tickets/SUP-1048", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 403
    finally:
        object.__setattr__(settings, "auth_enabled", original)


def test_invalid_status_transition_is_rejected() -> None:
    created = client.post(
        "/api/tickets",
        json={
            "subject": "Workflow transition test",
            "description": "This ticket is used to validate the controlled lifecycle transition rules.",
            "customer_name": "Workflow Customer",
            "customer_email": "workflow@example.com",
            "channel": "Web",
        },
    )
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    response = client.patch(f"/api/tickets/{ticket_id}/status", json={"status": "Closed"})
    assert response.status_code == 409


def test_ticket_history_is_persisted_for_a_valid_transition() -> None:
    created = client.post(
        "/api/tickets",
        json={
            "subject": "History persistence test",
            "description": "This ticket validates that a status transition creates durable history.",
            "customer_name": "History Customer",
            "customer_email": "history@example.com",
            "channel": "API",
        },
    )
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    reviewed = client.post(f"/api/tickets/{ticket_id}/review", json={"action": "approve"})
    assert reviewed.status_code == 200
    updated = client.patch(f"/api/tickets/{ticket_id}/status", json={"status": "In Progress", "reason": "Test assignment"})
    assert updated.status_code == 200
    history = client.get(f"/api/tickets/{ticket_id}/history")
    assert history.status_code == 200
    assert [event["to_status"] for event in history.json()][-2:] == ["Assigned", "In Progress"]


def test_assignment_cannot_bypass_required_human_review() -> None:
    created = client.post(
        "/api/tickets",
        json={
            "subject": "Mandatory review gate test",
            "description": "This ticket verifies that an AI triage recommendation cannot be assigned before review.",
            "customer_name": "Review Gate Customer",
            "customer_email": "review-gate@example.com",
            "channel": "Web",
        },
    )
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    blocked = client.patch(f"/api/tickets/{ticket_id}/status", json={"status": "Assigned"})
    assert blocked.status_code == 409
    reviewed = client.post(f"/api/tickets/{ticket_id}/review", json={"action": "approve"})
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "Assigned"


def test_retrieval_only_response_draft_records_sources_and_stays_governed() -> None:
    response = client.post("/api/tickets/SUP-1047/response-draft")
    assert response.status_code == 200
    draft = response.json()
    assert draft["provider"] == "retrieval-only-template"
    assert draft["approval_status"] == "draft"
    assert isinstance(draft["source_document_ids"], list)
    approved = client.post(f"/api/response-drafts/{draft['id']}/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["approval_status"] == "approved"

