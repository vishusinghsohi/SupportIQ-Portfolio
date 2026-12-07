# SupportIQ

AI-assisted customer support and ticket triage — an Applied Computer Science portfolio project.

[Explore the hosted application](https://supportiq-edu-pelqmjdk.northcentralus.cloudapp.azure.com/) (fictional tickets only; educational hosting window ends January 5, 2027 at 05:29 UTC).

## Business problem
Support teams need to prioritize incoming requests, assign ownership, track service deadlines and provide consistent replies. SupportIQ combines these tasks in a single auditable workflow.

## Capabilities
- Ticket intake, assignment, status tracking and customer feedback.
- Advisory machine learning for category, priority, sentiment and routing.
- Semantic knowledge retrieval with MiniLM and pgvector.
- Source-linked response drafts with staff review and separate publication approval.
- Role-based access, isolated workspaces and service-level reporting.

## Technology
React, TypeScript, Python, FastAPI, PostgreSQL, pgvector, SQLAlchemy, Alembic, scikit-learn, Docker and Azure.

## Architecture
```mermaid
flowchart LR
 U[Customer or agent] -->|HTTPS| C[Caddy]
 C --> W[React frontend]
 C --> A[FastAPI backend]
 A --> P[(PostgreSQL and pgvector)]
 A --> M[Advisory ML and retrieval]
 M --> P
 A --> H[Staff review]
 H --> A
```

## Responsible AI
Priority recommendations are provisional. Independent synthetic evaluation did not meet automated escalation acceptance criteria. Staff confirm priority and approve customer-facing drafts. The local export will not distribute trained model binaries or raw training data.

## Publication status
This private repository is being prepared as a curated source snapshot. Application export, screenshot review, licensing, reproducible setup, secret scans and CI verification must be completed before public release. The hosted application is maintained separately. No production credentials or deployment privileges belong here.
