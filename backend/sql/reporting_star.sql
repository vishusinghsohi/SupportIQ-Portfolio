CREATE SCHEMA IF NOT EXISTS reporting;

CREATE VIEW reporting.dim_date AS
WITH bounds AS (
    SELECT LEAST(MIN((created_at AT TIME ZONE 'UTC')::date), CURRENT_DATE) AS first_day,
           GREATEST(MAX((updated_at AT TIME ZONE 'UTC')::date), CURRENT_DATE) AS last_day
    FROM tickets
)
SELECT day::date AS date_key,
       EXTRACT(YEAR FROM day)::integer AS calendar_year,
       EXTRACT(QUARTER FROM day)::integer AS calendar_quarter,
       EXTRACT(MONTH FROM day)::integer AS month_number,
       to_char(day, 'YYYY-MM') AS year_month,
       EXTRACT(ISODOW FROM day)::integer AS weekday_number,
       to_char(day, 'FMDay') AS weekday_name
FROM bounds
CROSS JOIN LATERAL generate_series(date_trunc('year', first_day),
    date_trunc('year', last_day) + interval '1 year - 1 day', interval '1 day') AS days(day);

CREATE VIEW reporting.dim_department AS
SELECT id AS department_key, name AS department_name FROM departments
UNION ALL SELECT 0, 'Unassigned';

CREATE VIEW reporting.dim_agent AS
SELECT id AS agent_key, 'Agent ' || id AS agent_label, is_available FROM agents
UNION ALL SELECT 0, 'Unassigned', false;

CREATE VIEW reporting.dim_priority AS
SELECT priority_key, priority_name FROM analytics.dim_priority;

CREATE VIEW reporting.dim_status AS
SELECT status_key, status_name FROM analytics.dim_status;

CREATE VIEW reporting.fact_ticket AS
SELECT t.id AS ticket_key, t.public_id AS ticket_reference,
       (t.created_at AT TIME ZONE 'UTC')::date AS date_key,
       COALESCE(t.department_id, 0) AS department_key,
       COALESCE(t.assigned_agent_id, 0) AS agent_key,
       p.priority_key, s.status_key, t.channel, t.category, t.sentiment, t.data_origin,
       t.status IN ('Resolved', 'Closed') AS is_resolved,
       t.priority = 'Critical' AS is_critical,
       t.first_response_at IS NOT NULL AS has_response,
       t.created_at + t.sla_target_hours * interval '1 hour' AS response_due_at,
       (t.sla_breached OR COALESCE(t.first_response_at, CURRENT_TIMESTAMP)
         > t.created_at + t.sla_target_hours * interval '1 hour') AS sla_breached,
       EXTRACT(EPOCH FROM (t.first_response_at - t.created_at)) / 60 AS first_response_minutes,
       EXTRACT(EPOCH FROM (t.resolved_at - t.created_at)) / 3600 AS resolution_hours,
       (t.first_response_at AT TIME ZONE 'UTC')::date AS first_response_date_key,
       (t.resolved_at AT TIME ZONE 'UTC')::date AS resolved_date_key,
       prediction.review_required AS intake_review_required
FROM tickets t
JOIN reporting.dim_priority p ON t.priority = p.priority_name
JOIN reporting.dim_status s ON t.status = s.status_name
LEFT JOIN LATERAL (
    SELECT a.review_required
    FROM ai_predictions a WHERE a.ticket_id = t.id AND a.task = 'category'
    ORDER BY a.id LIMIT 1
) prediction ON true;

CREATE VIEW reporting.fact_sla_event AS
SELECT e.id AS sla_event_key, f.ticket_key, f.department_key, f.agent_key, f.priority_key, f.status_key,
       (e.created_at AT TIME ZONE 'UTC')::date AS date_key,
       e.event_type,
       CASE WHEN e.status = 'open' AND e.due_at < CURRENT_TIMESTAMP THEN 'breached' ELSE e.status END AS event_status,
       e.due_at, e.occurred_at
FROM sla_events e JOIN reporting.fact_ticket f ON f.ticket_key = e.ticket_id;

CREATE VIEW reporting.fact_review AS
SELECT r.id AS review_key, f.ticket_key, f.department_key, f.agent_key, f.priority_key, f.status_key,
       (r.created_at AT TIME ZONE 'UTC')::date AS date_key, r.action
FROM human_review_decisions r JOIN reporting.fact_ticket f ON f.ticket_key = r.ticket_id;

CREATE VIEW reporting.fact_prediction AS
SELECT a.id AS prediction_key, f.ticket_key, f.department_key, f.agent_key, f.priority_key, f.status_key,
       (a.created_at AT TIME ZONE 'UTC')::date AS date_key, a.task, a.confidence, a.review_required,
       a.model_version, a.source, a.policy_version
FROM ai_predictions a JOIN reporting.fact_ticket f ON f.ticket_key = a.ticket_id;

CREATE VIEW reporting.fact_feedback AS
SELECT c.id AS feedback_key, f.ticket_key, f.department_key, f.agent_key, f.priority_key, f.status_key,
       (c.created_at AT TIME ZONE 'UTC')::date AS date_key, c.rating
FROM customer_feedback c JOIN reporting.fact_ticket f ON f.ticket_key = c.ticket_id
WHERE c.rating BETWEEN 1 AND 5;

CREATE OR REPLACE VIEW analytics.sla_performance AS
SELECT COUNT(*) FILTER (WHERE NOT sla_breached) AS compliant_tickets,
       COUNT(*) FILTER (WHERE sla_breached) AS breached_tickets,
       COUNT(*) AS measurable_tickets,
       ROUND(100.0 * COUNT(*) FILTER (WHERE NOT sla_breached) / NULLIF(COUNT(*), 0), 2) AS compliance_rate
FROM reporting.fact_ticket WHERE has_response OR sla_breached;
