"""Policy inventory and lexical retrieval checks without a live database or encoder."""
from types import SimpleNamespace

import pytest

from app.services.portfolio_knowledge import PORTFOLIO_POLICIES, seed_portfolio_knowledge
from app.services.response_assistant import _tokens, _unsafe, retrieve_documents


def test_policy_inventory():
    assert len(PORTFOLIO_POLICIES) == 15
    assert len({row[0] for row in PORTFOLIO_POLICIES}) == 15
    for suffix, title, category, content in PORTFOLIO_POLICIES:
        assert len("KB-PORTFOLIO-" + suffix) <= 40
        assert title and category and content
        assert not _unsafe(title) and not _unsafe(content)


@pytest.mark.parametrize(("subject", "description", "expected"), [
    ("Duplicate subscription charge", "Two duplicate subscription charges appeared on my invoice", "BILLING"),
    ("Password reset email", "Password reset email is missing from spam", "LOGIN"),
    ("API timeout", "API timeout with request IDs and UTC timestamps", "API"),
    ("Webhook delivery", "Missing webhook delivery identifier and retry history", "WEBHOOK"),
    ("Slow dashboard", "Dashboard loading problem and slow page load time", "PERFORMANCE"),
    ("Audit report export", "Need an audit report data export for a date range", "EXPORT"),
])
def test_relevant_policy_retrieval(subject, description, expected):
    docs = [SimpleNamespace(id=i, public_id="KB-PORTFOLIO-" + row[0], title=row[1],
                            category=row[2], content=row[3])
            for i, row in enumerate(PORTFOLIO_POLICIES)]
    db = SimpleNamespace(info={"organization_id": 2}, scalars=lambda query: docs)
    results = retrieve_documents(db, SimpleNamespace(subject=subject, description=description))
    assert "KB-PORTFOLIO-" + expected in [doc.public_id for doc in results]


def test_out_of_scope_abstains():
    docs = [SimpleNamespace(id=i, title=row[1], category=row[2], content=row[3])
            for i, row in enumerate(PORTFOLIO_POLICIES)]
    db = SimpleNamespace(info={"organization_id": 2}, scalars=lambda query: docs)
    assert retrieve_documents(db, SimpleNamespace(subject="Jupiter Saturn", description="Orbital astronomy")) == []


@pytest.mark.parametrize("scope", [None, 1])
def test_requires_nonlegacy_scope(scope):
    with pytest.raises(ValueError):
        seed_portfolio_knowledge(SimpleNamespace(info={"organization_id": scope}))
