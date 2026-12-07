# SupportIQ — AI-assisted customer support

A cloud-hosted Applied Computer Science portfolio project that brings ticket intake, triage, assignment, service-level tracking and customer communication into one auditable workflow.

**[Explore the hosted application](https://supportiq-edu-pelqmjdk.northcentralus.cloudapp.azure.com/)** · [Architecture](docs/architecture.md) · [Case study](docs/portfolio-case-study.md) · [Run locally](docs/local-development.md)

Use fictional support tickets only. Create an account and verify your email (check Spam if necessary). The authorized educational hosting window ends January 5, 2027 at 05:29 UTC.

![Hosted SupportIQ landing page](docs/screenshots/portfolio-landing.png)

## Languages & technologies

| Language / format | Used for |
| --- | --- |
| Python | FastAPI backend, ML, data processing and automated tests |
| TypeScript / TSX | React frontend, API integration and browser tests |
| JavaScript | Frontend build and styling configuration |
| SQL | PostgreSQL schema, reporting views and analytics |
| DAX | Power BI reporting measures |
| HTML | Frontend entry document |
| CSS | Application layout and styling |
| YAML | Docker Compose and GitHub Actions workflows |
| Shell (Bash / sh) | Container build commands and CI scripts |
| Dockerfile | Container image build definitions |

Python and TypeScript are the main application languages; SQL and DAX support data and BI. YAML and Dockerfile are configuration/build formats rather than general-purpose programming languages.

## Problem and solution

Support teams need to recognize urgent requests, assign ownership, track response deadlines and reply consistently. SupportIQ centralizes these tasks while keeping people accountable for critical decisions.

| Capability | Business purpose |
| --- | --- |
| Ticket lifecycle and SLA tracking | Track ownership, deadlines and resolution |
| Advisory ML triage | Suggest category, priority, sentiment and routing |
| Semantic knowledge retrieval | Find relevant fictional policy passages with MiniLM and pgvector |
| Response assistant | Prepare source-linked drafts with separate review and publication |
| Isolated workspaces and reporting | Protect tenant boundaries and measure operational performance |

![Local agent inbox with an authored fictional ticket](docs/screenshots/fictional-ticket-inbox.png)

## Architecture

```mermaid
flowchart LR
 U[Customer or agent] -->|HTTPS| C[Caddy]
 C --> W[React / nginx]
 C --> A[FastAPI]
 A --> P[(PostgreSQL + pgvector)]
 A --> M[Advisory ML and semantic retrieval]
 M --> P
 A --> H[Staff review and approval]
 H --> A
```

**Stack:** React · TypeScript · Python · FastAPI · SQLAlchemy · Alembic · PostgreSQL · pgvector · scikit-learn · MiniLM · Docker · Azure · GitHub Actions

## Engineering evidence

| Check | Documented original-project result |
| --- | --- |
| Backend tests | 58 passed |
| Frontend validation | 3 component and 4 Chromium scenarios passed |
| Hosted v1.1 mixed-request test | 24 requests, zero errors, 323 ms p95 |
| Isolated encrypted backup restoration | 14.77 seconds |

These are historical test results from the private engineering project, not a service guarantee or an assertion that the independent portfolio export has passed. See [evidence and limits](docs/evidence.md) and this repository's Actions tab for export-specific results.

## Responsible AI and security

Priority is provisional. Independent fictional evaluation did not meet automated escalation thresholds. Staff must confirm priority and approve replies. The application uses revocable sessions, scoped membership and PostgreSQL row-level security. Raw training data and trained weights are not distributed; the local application uses its rule-based fallback by default. Optional semantic retrieval can be enabled without an external generative provider.

## Run locally

Install Git and Docker with Compose v2. Use a regular local checkout outside cloud-synced folders.

```powershell
git clone https://github.com/vishusinghsohi/SupportIQ-Portfolio.git
cd SupportIQ-Portfolio
Copy-Item .env.example .env
docker compose up --build --detach --wait
```

Open http://localhost:5173 and sign in with a fictional seeded account. See the [local setup guide](docs/local-development.md) for roles, tests and optional retrieval.

## Documentation

- [Architecture and API](docs/architecture.md) · [API contract](docs/api-contract.md) · [Database](docs/database-er-diagram.md)
- [Model card](reports/ml/model_card.md) · [Responsible AI](docs/responsible-ai.md) · [Dataset attribution](docs/dataset-attribution.md)
- [Reporting](docs/bi-reporting.md) · [Deployment design](docs/deployment.md) · [Security](SECURITY.md)

This source snapshot intentionally excludes production credentials, operator scripts, historical operational reports and private model bundles. The live site is maintained separately. CI here is validation only. [Publication and licensing](docs/publication.md).
