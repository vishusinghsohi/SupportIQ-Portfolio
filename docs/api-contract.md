# SupportIQ API contract summary

FastAPI exposes the interactive contract at `/docs`. Ticket routes use the public reference, such as `SUP-1047`. Draft approval and publication use the numeric draft ID.

| Method | Route | Access and behavior |
|---|---|---|
| GET | `/api/health` | Public. Returns 503 if the database check fails. |
| POST | `/api/auth/login` | Public with a stricter rate limit. Returns a bearer token. |
| GET | `/api/auth/me` | Authenticated. Returns the current user and roles. |
| GET | `/api/dashboard` | Staff across the workspace. Customers see their own records. |
| GET, POST | `/api/tickets` | Read or create tickets in role scope. Customer intake requires the signed-in email. |
| GET | `/api/tickets/{id}` | Ticket owner and staff. Includes the SLA deadline and allowed status transitions. |
| POST | `/api/tickets/{id}/review` | Staff. Approve or supply an explicit override with a reason. |
| PATCH | `/api/tickets/{id}/status` | Staff. Apply a valid transition subject to the review gate. |
| POST | `/api/tickets/{id}/assignment` | Staff. Assign an active, available agent. |
| GET | `/api/tickets/{id}/history` | Ticket owner and staff. Internal actor/reason details are visible to staff. |
| GET, POST | `/api/tickets/{id}/comments` | Owner and staff. Only staff can read and write internal notes. A public staff comment records the first response. |
| GET, POST | `/api/tickets/{id}/feedback` | Owner and staff can read. Only the owner of a resolved or closed ticket can submit once. |
| POST | `/api/tickets/{id}/response-draft` | Staff. Create a persisted draft with provider, model, citations and status. |
| GET | `/api/tickets/{id}/response-drafts` | Staff. List saved drafts and approval states. |
| POST | `/api/response-drafts/{id}/approve` | Staff. Approve a qualifying draft for later publication. |
| POST | `/api/response-drafts/{id}/send` | Staff. Publish an approved draft once to the ticket conversation. |
| GET | `/api/knowledge-base` | Authenticated. Read approved fictional demo policy passages. |
| GET | `/api/audit-logs`, `/api/agents`, `/api/policy` | Staff. Read audit events, active agent roster or deployed settings. |
| GET | `/api/departments` | Authenticated. Read routing departments. |

`GET /api/tickets` accepts `search`, `status`, `priority`, `department`, `limit`, and `offset`. Ownership is filtered before pagination. Draft statuses include `draft`, `blocked`, `unsupported`, `approved`, and `sent`. The publication operation is idempotent after a draft is sent. Workflow conflicts return HTTP 409. Rate limits return HTTP 429 with a `Retry-After` header.
