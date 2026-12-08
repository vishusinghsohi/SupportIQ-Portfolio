"""Authored fictional policy library for isolated portfolio workspaces."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import KnowledgeBaseDocument
from app.services.semantic_search import index_documents
from app.services.time_service import utc_now

# Stable IDs; these are fictional examples, not real company policies.
PORTFOLIO_POLICIES = (
    ("BILLING", "Duplicate subscription invoice", "Billing", "For duplicate subscription charges, compare invoice numbers and transaction dates against the fictional billing ledger. Billing and Finance must verify duplicate payment before authorizing an adjustment. Never request full card details or promise a refund date."),
    ("REFUND", "Refund status and payment adjustments", "Billing", "For an already requested refund or payment adjustment, ask for the invoice reference and date of the original request. Billing and Finance checks the refund approval and processor status. Explain that settlement timing depends on the payment processor; do not promise a date or claim a refund was issued without verification."),
    ("LOGIN", "Password reset and login troubleshooting", "Technical Support", "For password reset email or login failure, verify the workspace URL, check spam and confirm that the email address is correct. Request a new reset link through the approved sign-in page. Never ask for passwords or reset tokens. Escalate widespread login failures to Incident Management."),
    ("SSO", "Single sign-on and account access", "Account Management", "For single sign-on or SSO errors, collect the workspace URL and non-sensitive error message. Ask an authorized workspace administrator to confirm identity provider membership and configuration. Do not bypass authentication or request credentials. Escalate persistent failures to Technical Support."),
    ("OUTAGE", "Service outage and incident escalation", "Operations", "When multiple users cannot access a production workspace or service is unavailable, confirm affected services, start time and business impact. Escalate widespread outages immediately to Incident Management. Communicate verified impact and next update time only; do not promise restoration times."),
    ("SECURITY", "Suspicious login and compromised account", "Security", "For suspicious login, unauthorized access or suspected account compromise, record non-sensitive observations and escalate to Incident Management. Advise the customer to use the approved account recovery process and an authorized administrator to review sessions. Never request passwords, access tokens or authentication codes."),
    ("API", "API timeout and integration troubleshooting", "Developer Platform", "For API timeout, connection errors or integration failures, collect request IDs, UTC timestamps and sanitized error codes. Use exponential backoff for transient failures and verify idempotency before retrying writes. Escalate persistent failures to Technical Support. Never request API secrets."),
    ("WEBHOOK", "Webhook delivery and retry failures", "Developer Platform", "For missing webhook delivery, confirm event type, endpoint availability, delivery identifier and sanitized HTTP response code. Check retry history and whether the receiving system handles duplicate events safely. Do not disclose signing secrets. Escalate repeated delivery failures to Technical Support."),
    ("PERMISSIONS", "Workspace roles and permissions", "Account Management", "For missing permissions or access denied to a workspace feature, confirm the requested feature and current role. Ask an authorized workspace administrator to review membership and least-privilege access. Do not grant elevated roles without authorization or bypass access controls."),
    ("INVOICE", "Invoice copy and billing records", "Billing", "For an invoice copy or billing statement request, ask for the relevant billing period and invoice reference if available. Verify that the requester is authorized to access the billing record. Route to Billing and Finance; do not send another organization's invoice."),
    ("RENEWAL", "Subscription renewal and cancellation", "Billing", "For subscription renewal, cancellation or plan termination, confirm the subscription reference and requested effective date. Billing and Finance verifies the applicable agreement and renewal status before confirming changes. Do not invent cancellation fees or promise immediate termination."),
    ("SEATS", "Subscription seats and plan changes", "Account Management", "For adding or removing subscription seats or changing a plan, confirm the requested seat count and workspace. An authorized account administrator must approve the change. Billing and Finance verifies any pricing impact before commitments are made."),
    ("PERFORMANCE", "Slow dashboard and application performance", "Technical Support", "For a slow dashboard or page loading problem, collect the affected page, approximate load time, UTC timestamp and whether other users are affected. Check whether the issue persists in a supported browser. Escalate recurring performance degradation to Technical Support."),
    ("EXPORT", "Audit report and data export", "Product Support", "For an audit report or data export request, confirm report type, date range and authorized workspace. Use the approved export feature where available. Verify permissions and avoid exporting unrelated customer data. Escalate missing report functionality to Product Support."),
    ("FEEDBACK", "Product feature request and feedback", "Product Support", "For a new feature request or product feedback, record the requested behavior, business use case and impact. Route to Product Support for review. Acknowledge the suggestion without promising a roadmap date or implementation."),
)


def seed_portfolio_knowledge(db: Session, *, semantic_search: bool | None = None) -> int:
    """Insert missing policies in the active non-legacy tenant; preserve existing edits."""
    organization_id = db.info.get("organization_id")
    if not organization_id or organization_id == 1:
        raise ValueError("Portfolio knowledge requires an active non-legacy organization")
    existing = set(db.scalars(select(KnowledgeBaseDocument.public_id).where(
        KnowledgeBaseDocument.organization_id == organization_id
    )))
    added = 0
    for suffix, title, category, content in PORTFOLIO_POLICIES:
        public_id = f"KB-PORTFOLIO-{suffix}"
        if public_id in existing:
            continue
        db.add(KnowledgeBaseDocument(
            organization_id=organization_id, public_id=public_id, title=title,
            category=category, content=content,
            source_uri="SupportIQ authored fictional portfolio policy",
            fictional_demo=False, updated_at=utc_now(),
        ))
        added += 1
    db.flush()
    if added and (settings.semantic_search if semantic_search is None else semantic_search):
        index_documents(db)
    return added
