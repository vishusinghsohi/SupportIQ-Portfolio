# SupportIQ architecture

SupportIQ retains its React frontend, FastAPI service, SQLAlchemy repositories, Alembic migrations, and PostgreSQL database. The local SQLite profile supports the operational workflow and lexical drafting. The PostgreSQL profile also supports semantic retrieval and BI.

```mermaid
flowchart LR
    Customer[Customer portal] --> UI[React workspace]
    Staff[Agent and manager workspace] --> UI
    UI --> API[FastAPI authentication, roles, and rate limiting]
    API --> Tickets[Ticket workflow and SLA service]
    Tickets --> Rules[Deterministic critical incident policy]
    Tickets --> ML[Calibrated triage or rule fallback]
    Rules --> Review[Incident queue and human review]
    ML --> Review
    Review --> DB[(PostgreSQL and pgvector)]
    Tickets --> DB
    API --> Draft[Response assistant]
    Draft --> DB
    Draft --> Chat[Optional Ollama or OpenAI]
    Draft --> Approval[Persisted staff approval]
    Approval --> Publish[Explicit portal publication]
    Publish --> Tickets
    DB --> Star[Reporting views and CSV snapshot]
    Star --> PowerBI[Power BI Desktop]
```

```mermaid
sequenceDiagram
    participant C as Customer
    participant A as Agent
    participant S as FastAPI
    participant P as PostgreSQL
    participant M as Optional model
    C->>S: Submit ticket
    S->>P: Save ticket, predictions, SLA deadline, and history
    A->>S: Review recommendation and assign
    S->>P: Save review and assignment
    A->>S: Create draft
    S->>P: Fetch matching policy passages
    opt Retrieval passes threshold and provider is enabled
        S->>M: Send ticket excerpt and bounded source passages
        M-->>S: Return draft and cited source IDs
    end
    S->>P: Save provider, source IDs, and draft state
    A->>S: Approve draft
    S->>P: Record human approval
    A->>S: Publish approved draft
    S->>P: Save public comment and first-response event
    C->>S: View reply and submit feedback after resolution
```

MiniLM produces 384-dimensional chunk embeddings. The index command updates them in one transaction. PostgreSQL ranks current fictional policy passages by exact cosine distance. Known prompt-injection markers block input before external calls. Empty retrieval or provider abstention becomes an unsupported draft. Provider failures return a labelled template using qualifying sources. Generated citations are checked against retrieved IDs. Human verification covers factual grounding and customer wording. [Sentence Transformers encoder](https://www.sbert.net/docs/package_reference/sentence_transformer/model.html) · [pgvector cosine search](https://github.com/pgvector/pgvector)

Critical incident rules run before the model and set Incident Management and an escalation status. Model predictions remain in review until confirmed. Pending review blocks assignment and progression. PostgreSQL row locks serialize ticket mutations and response transitions. The first public staff reply records the actual first-response event. Pending breaches appear in dashboard queries once their UTC deadline passes.

Authentication uses short-lived JWTs and current account roles in the database. In explicit demo mode, synthetic accounts and sources support local replay. Staff share the operational workspace. The reporting schema projects metadata and durations independently of customer and staff text. [Power BI build guide](bi-reporting.md) · [Backup and restore](backup-restore.md)

## SaaS beta trust boundary

```mermaid
flowchart LR
    Browser[Browser] -->|Same-origin HTTPS| Web[React and nginx]
    Web --> API[FastAPI]
    API --> Session[Revocable session and organization membership]
    Session -->|Sets transaction scope| RLS[PostgreSQL row-level security]
    RLS --> Records[Tickets, knowledge, audit and reporting]
    RLS --> Retrieval[Organization-scoped retrieval]
    Migration[Separate migration identity] -->|Schema and grants| RLS
```

A beta user signs in with a secure cookie and can switch between organizations where they have an active membership. Each organization currently has one default workspace. Ticket visibility within a workspace still follows the customer and staff roles. PostgreSQL policies enforce the active organization and composite foreign keys protect relationships between tenant records. The migration identity owns schema changes and the API identity runs with restricted grants. The cloud configuration starts with rule-based triage and retrieval-only response drafts. The deployment guide shows the private Azure network and public ingress approval sequence. [Deployment architecture](../DEPLOYMENT_GUIDE.md) · [Local evidence](../PRODUCTION_READINESS.md)
