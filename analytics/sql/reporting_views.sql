-- Governed reporting layer for PostgreSQL.
-- Grain is documented in docs/bi-reporting.md. These are read-only views over
-- operational tables; they do not duplicate or mutate ticket data.
CREATE SCHEMA IF NOT EXISTS analytics;

CREATE OR REPLACE VIEW analytics.dim_date AS
SELECT DISTINCT created_at::date AS date_key,
       EXTRACT(YEAR FROM created_at)::integer AS year,
       EXTRACT(QUARTER FROM created_at)::integer AS quarter,
       EXTRACT(MONTH FROM created_at)::integer AS month,
       EXTRACT(ISODOW FROM created_at)::integer AS iso_day_of_week
FROM tickets;

CREATE OR REPLACE VIEW analytics.dim_department AS
SELECT id AS department_key, name AS department_name, created_at
FROM departments;

CREATE OR REPLACE VIEW analytics.dim_agent AS
SELECT a.id AS agent_key, a.user_id, u.full_name AS agent_name,
       u.email, a.department_id, a.is_available
FROM agents a
JOIN users u ON u.id = a.user_id;

CREATE OR REPLACE VIEW analytics.dim_priority AS
SELECT priority_key, priority_name
FROM (VALUES (1, 'Critical'), (2, 'High'), (3, 'Medium'), (4, 'Low')) AS priorities(priority_key, priority_name);

CREATE OR REPLACE VIEW analytics.dim_status AS
SELECT status_key, status_name
FROM (VALUES
    (1, 'New'), (2, 'AI Triaged'), (3, 'Human Review'), (4, 'Assigned'),
    (5, 'In Progress'), (6, 'Pending Customer'), (7, 'Resolved'),
    (8, 'Closed'), (9, 'Reopened'), (10, 'Escalated')
) AS statuses(status_key, status_name);

-- Fact grain: one row per operational ticket.
CREATE OR REPLACE VIEW analytics.fact_tickets AS
SELECT t.id AS ticket_key,
       t.public_id,
       t.created_at::date AS date_key,
       t.customer_id,
       t.department_id AS department_key,
       t.assigned_agent_id AS agent_key,
       t.priority,
       t.status,
       t.category,
       t.sentiment,
       t.data_origin,
       t.created_at,
       t.first_response_at,
       t.resolved_at,
       t.sla_breached,
       EXTRACT(EPOCH FROM (t.first_response_at - t.created_at)) / 60 AS first_response_minutes,
       EXTRACT(EPOCH FROM (t.resolved_at - t.created_at)) / 3600 AS resolution_hours
FROM tickets t;

-- Fact grain: one row per SLA event.
CREATE OR REPLACE VIEW analytics.fact_sla_events AS
SELECT id AS sla_event_key, ticket_id AS ticket_key, policy_id,
       event_type, status, due_at, occurred_at, created_at
FROM sla_events;

-- Fact grain: one row per prediction/task decision.
CREATE OR REPLACE VIEW analytics.fact_ai_predictions AS
SELECT id AS prediction_key, ticket_id AS ticket_key, task,
       predicted_value, confidence, review_required, model_version,
       source, policy_version, created_at
FROM ai_predictions;

-- Fact grain: one row per human review decision.
CREATE OR REPLACE VIEW analytics.fact_ticket_reviews AS
SELECT id AS review_key, ticket_id AS ticket_key, reviewer_user_id,
       action, original_priority, new_priority, original_department,
       new_department, created_at
FROM human_review_decisions;

CREATE OR REPLACE VIEW analytics.daily_ticket_volume AS
SELECT date_key, COUNT(*) AS ticket_count
FROM analytics.fact_tickets
GROUP BY date_key;

CREATE OR REPLACE VIEW analytics.department_workload AS
SELECT COALESCE(d.department_name, 'Unassigned') AS department_name,
       COUNT(*) AS ticket_count,
       COUNT(*) FILTER (WHERE f.status NOT IN ('Resolved', 'Closed')) AS open_ticket_count
FROM analytics.fact_tickets f
LEFT JOIN analytics.dim_department d ON d.department_key = f.department_key
GROUP BY COALESCE(d.department_name, 'Unassigned');

CREATE OR REPLACE VIEW analytics.sla_performance AS
SELECT COUNT(*) FILTER (WHERE sla_breached = FALSE) AS compliant_tickets,
       COUNT(*) FILTER (WHERE sla_breached = TRUE) AS breached_tickets,
       COUNT(*) AS measurable_tickets,
       ROUND(100.0 * COUNT(*) FILTER (WHERE sla_breached = FALSE) / NULLIF(COUNT(*), 0), 2) AS compliance_rate
FROM analytics.fact_tickets
WHERE first_response_at IS NOT NULL OR sla_breached = TRUE;
