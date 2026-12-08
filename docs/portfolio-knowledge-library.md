# Portfolio knowledge library

Fifteen authored fictional support policies, seeded in new self-service and invitation workspaces. The legacy local demonstration retains its original four documents. No external documents, real customer records, model retraining or provider changes are introduced.

## KB-PORTFOLIO-BILLING — Duplicate subscription invoice

For duplicate subscription charges, compare invoice numbers and transaction dates against the fictional billing ledger. Billing and Finance must verify duplicate payment before authorizing an adjustment. Never request full card details or promise a refund date.

## KB-PORTFOLIO-REFUND — Refund status and payment adjustments

For an already requested refund or payment adjustment, ask for the invoice reference and date of the original request. Billing and Finance checks the refund approval and processor status. Explain that settlement timing depends on the payment processor; do not promise a date or claim a refund was issued without verification.

## KB-PORTFOLIO-LOGIN — Password reset and login troubleshooting

For password reset email or login failure, verify the workspace URL, check spam and confirm that the email address is correct. Request a new reset link through the approved sign-in page. Never ask for passwords or reset tokens. Escalate widespread login failures to Incident Management.

## KB-PORTFOLIO-SSO — Single sign-on and account access

For single sign-on or SSO errors, collect the workspace URL and non-sensitive error message. Ask an authorized workspace administrator to confirm identity provider membership and configuration. Do not bypass authentication or request credentials. Escalate persistent failures to Technical Support.

## KB-PORTFOLIO-OUTAGE — Service outage and incident escalation

When multiple users cannot access a production workspace or service is unavailable, confirm affected services, start time and business impact. Escalate widespread outages immediately to Incident Management. Communicate verified impact and next update time only; do not promise restoration times.

## KB-PORTFOLIO-SECURITY — Suspicious login and compromised account

For suspicious login, unauthorized access or suspected account compromise, record non-sensitive observations and escalate to Incident Management. Advise the customer to use the approved account recovery process and an authorized administrator to review sessions. Never request passwords, access tokens or authentication codes.

## KB-PORTFOLIO-API — API timeout and integration troubleshooting

For API timeout, connection errors or integration failures, collect request IDs, UTC timestamps and sanitized error codes. Use exponential backoff for transient failures and verify idempotency before retrying writes. Escalate persistent failures to Technical Support. Never request API secrets.

## KB-PORTFOLIO-WEBHOOK — Webhook delivery and retry failures

For missing webhook delivery, confirm event type, endpoint availability, delivery identifier and sanitized HTTP response code. Check retry history and whether the receiving system handles duplicate events safely. Do not disclose signing secrets. Escalate repeated delivery failures to Technical Support.

## KB-PORTFOLIO-PERMISSIONS — Workspace roles and permissions

For missing permissions or access denied to a workspace feature, confirm the requested feature and current role. Ask an authorized workspace administrator to review membership and least-privilege access. Do not grant elevated roles without authorization or bypass access controls.

## KB-PORTFOLIO-INVOICE — Invoice copy and billing records

For an invoice copy or billing statement request, ask for the relevant billing period and invoice reference if available. Verify that the requester is authorized to access the billing record. Route to Billing and Finance; do not send another organization's invoice.

## KB-PORTFOLIO-RENEWAL — Subscription renewal and cancellation

For subscription renewal, cancellation or plan termination, confirm the subscription reference and requested effective date. Billing and Finance verifies the applicable agreement and renewal status before confirming changes. Do not invent cancellation fees or promise immediate termination.

## KB-PORTFOLIO-SEATS — Subscription seats and plan changes

For adding or removing subscription seats or changing a plan, confirm the requested seat count and workspace. An authorized account administrator must approve the change. Billing and Finance verifies any pricing impact before commitments are made.

## KB-PORTFOLIO-PERFORMANCE — Slow dashboard and application performance

For a slow dashboard or page loading problem, collect the affected page, approximate load time, UTC timestamp and whether other users are affected. Check whether the issue persists in a supported browser. Escalate recurring performance degradation to Technical Support.

## KB-PORTFOLIO-EXPORT — Audit report and data export

For an audit report or data export request, confirm report type, date range and authorized workspace. Use the approved export feature where available. Verify permissions and avoid exporting unrelated customer data. Escalate missing report functionality to Product Support.

## KB-PORTFOLIO-FEEDBACK — Product feature request and feedback

For a new feature request or product feedback, record the requested behavior, business use case and impact. Route to Product Support for review. Acknowledge the suggestion without promising a roadmap date or implementation.

New response drafts use recent public ticket comments along with the original request. Internal notes stay out of retrieval. Public customer updates renew triage review and invalidate unsent drafts. Confirmed priority and SLA remain in effect until human review. An agent approves and publishes the replacement draft in separate actions.

For an existing portfolio database, `python -m app.services.portfolio_backfill` lists eligible organizations. A repeatable `--organization ID` selects specific workspaces. After verifying a recoverable backup, add `--apply` to insert missing policies and rebuild the local MiniLM index. The command preserves existing articles and embedding row IDs. Repeating it should insert zero policies.
