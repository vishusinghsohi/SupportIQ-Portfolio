from dataclasses import replace
import json
from types import SimpleNamespace

from fastapi import HTTPException
import httpx
import pytest

from app.api import accounts as routes
from app.core.config import settings
from app.services import accounts


def test_registration_can_be_closed(monkeypatch):
    monkeypatch.setattr(routes, "settings", replace(settings, registration_enabled=False))
    with pytest.raises(HTTPException) as rejected:
        routes.register(None, None, None)
    assert rejected.value.status_code == 403


@pytest.mark.parametrize("status", [201, 429, 500])
def test_brevo_transport_contract(monkeypatch, status):
    origin = "https://supportiq.example.com"
    monkeypatch.setattr(accounts, "settings", replace(
        settings, email_provider="brevo", public_origin=origin,
        smtp_sender="support@example.com", brevo_api_key="fixture-key",
    ))
    recipient = "qa@example.com"

    def post(url, *, headers, json, timeout, follow_redirects):
        assert url == "https://api.brevo.com/v3/smtp/email"
        assert headers["api-key"] == "fixture-key"
        assert json["to"] == [{"email": recipient}]
        assert f"\n\n{origin}/account#register=fixture-token\n\n" in json["textContent"]
        assert "expires in 30 minutes" in json["textContent"]
        assert not follow_redirects and timeout == 8
        return SimpleNamespace(status_code=status)

    monkeypatch.setattr(httpx, "post", post)
    if status == 201:
        accounts._send_email(recipient, "register", "fixture-token")
    else:
        with pytest.raises(HTTPException) as unavailable:
            accounts._send_email(recipient, "register", "fixture-token")
        assert unavailable.value.detail == "Account email is temporarily unavailable"


@pytest.mark.parametrize("status", [202, 403, 429])
def test_azure_email_managed_identity_transport(monkeypatch, status):
    endpoint = "https://qa.communication.azure.com"
    sender = "DoNotReply@qa.azurecomm.net"
    monkeypatch.setattr(accounts, "settings", replace(settings, email_provider="acs", acs_email_endpoint=endpoint,
                                                       smtp_sender=sender, public_origin="https://qa.example.com"))
    original_client = httpx.Client

    def request(message):
        if message.method == "GET":
            assert message.url.host == "169.254.169.254"
            assert message.headers["Metadata"] == "true"
            assert message.url.params["resource"] == "https://communication.azure.com/"
            return httpx.Response(200, json={"access_token": "fictional-fixture-token"})
        assert message.url == f"{endpoint}/emails:send?api-version=2023-03-31"
        assert message.headers["Authorization"] == "Bearer fictional-fixture-token"
        body = json.loads(message.content)
        assert body["senderAddress"] == sender and body["recipients"]["to"] == [{"address": "test@example.com"}]
        assert "/account#register=fixture-token" in body["content"]["plainText"]
        assert body["userEngagementTrackingDisabled"] is True
        return httpx.Response(status)

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(transport=httpx.MockTransport(request), **kwargs))
    if status == 202:
        accounts._send_email("test@example.com", "register", "fixture-token")
    else:
        with pytest.raises(HTTPException) as unavailable:
            accounts._send_email("test@example.com", "register", "fixture-token")
        assert unavailable.value.status_code == 503


@pytest.mark.parametrize(("purpose", "expiry"), (("register", "30 minutes"), ("reset", "20 minutes"), ("invite", "24 hours")))
def test_account_email_describes_purpose_and_expiry(monkeypatch, purpose, expiry):
    origin = "https://supportiq.example.com"
    monkeypatch.setattr(accounts, "settings", replace(settings, public_origin=origin, smtp_sender="support@example.com"))
    sent = []
    monkeypatch.setattr(accounts, "send_service_email", lambda *message: sent.append(message))
    accounts._send_email("qa@example.com", purpose, "fictional-token")
    _, subject, body = sent[0]
    assert "SupportIQ" in subject
    assert f"\n\n{origin}/account#{purpose}=fictional-token\n\n" in body
    assert body.count("https://") == 1 and f"expires in {expiry}" in body

