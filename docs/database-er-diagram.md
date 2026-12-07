# SupportIQ Database ER Diagram

The operational schema supports the ticket lifecycle, semantic retrieval, and response governance. Separate reporting views publish a dimensional model from these records.

```mermaid
erDiagram
    USERS ||--o{ USER_ROLES : has
    ROLES ||--o{ USER_ROLES : grants
    USERS ||--o| AGENTS : represents
    DEPARTMENTS ||--o{ AGENTS : contains
    CUSTOMERS ||--o{ TICKETS : submits
    DEPARTMENTS ||--o{ TICKETS : routes
    TICKET_CATEGORIES ||--o{ TICKETS : classifies
    AGENTS ||--o{ TICKETS : assigned
    TICKETS ||--o{ TICKET_ASSIGNMENTS : receives
    AGENTS ||--o{ TICKET_ASSIGNMENTS : handles
    TICKETS ||--o{ TICKET_STATUS_HISTORY : records
    TICKETS ||--o{ TICKET_COMMENTS : contains
    USERS ||--o{ TICKET_COMMENTS : authors
    TICKETS ||--o{ GENERATED_RESPONSES : drafts
    USERS ||--o{ GENERATED_RESPONSES : approves
    TICKETS ||--o{ AI_PREDICTIONS : produces
    TICKETS ||--o{ HUMAN_REVIEW_DECISIONS : reviews
    TICKETS ||--o{ SLA_EVENTS : measures
    SLA_POLICIES ||--o{ SLA_EVENTS : governs
    TICKETS ||--o| CUSTOMER_FEEDBACK : receives
    TICKETS ||--o{ AUDIT_LOGS : traces
    KNOWLEDGE_BASE_DOCUMENTS ||--o{ DOCUMENT_EMBEDDINGS : chunks

    USERS { int id PK; string email UK; string full_name; boolean is_active }
    ROLES { int id PK; string name UK }
    AGENTS { int id PK; int user_id FK; int department_id FK }
    CUSTOMERS { int id PK; string email UK; string name }
    TICKETS { int id PK; string public_id UK; int customer_id FK; string status; string priority; datetime created_at }
    AI_PREDICTIONS { int id PK; int ticket_id FK; string task; string predicted_value; float confidence }
    HUMAN_REVIEW_DECISIONS { int id PK; int ticket_id FK; string action; string note; datetime created_at }
    GENERATED_RESPONSES { int id PK; int ticket_id FK; string provider; string approval_status; json source_document_ids }
    DOCUMENT_EMBEDDINGS { int id PK; int document_id FK; text embedding_model; vector semantic_embedding }
    SLA_EVENTS { int id PK; int ticket_id FK; string event_type; datetime due_at; string status }
```

See [backend/app/models/entities.py](../backend/app/models/entities.py) and [backend/alembic/versions/0001_initial_schema.py](../backend/alembic/versions/0001_initial_schema.py) for the implementation source.
