# SupportIQ Power BI construction guide

The PostgreSQL `reporting` schema exposes five dimensions and five fact views. The API and reporting layer use the same first-response SLA definition. Import mode reports the database state at refresh time. Power BI Desktop assembly and publication remain manual. [Microsoft star schema guidance](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)

## 1. Load the data

**CSV path.** Compose keeps PostgreSQL on the internal Docker network. Export the current database and copy the files to your machine.

```powershell
docker compose exec -T backend python -m app.services.export_reporting /tmp/supportiq-bi
docker compose cp backend:/tmp/supportiq-bi ./analytics/export
```

Use **Get data → Text/CSV** for each UTF-8 file. Name each table after the view, for example `fact_ticket`. Import both keys and foreign keys as Whole Number except the date keys, which use Date. Use Date/Time for SLA timestamps, Decimal Number for duration and confidence, and True/False for boolean fields. Keep ticket references and category labels as text. Disable auto date/time for the file.

**Direct PostgreSQL path.** Where a read-only database endpoint is deliberately available, connect with **Get data → PostgreSQL database → Import** and select the same ten views under `reporting`. Grant the reporting role `USAGE` on `reporting` and `SELECT` on its views. Do not give it access to operational tables or the legacy `analytics` schema, which includes staff identity fields. [Microsoft PostgreSQL connector](https://learn.microsoft.com/en-us/power-query/connectors/postgresql)

## 2. Create relationships

For each of the five fact tables, create one-to-many, single-direction relationships **from** the dimensions **to** matched fact keys. Disable automatic relationship detection and delete any inferred fact-to-fact relationships.

| Dimension | Key | Description |
|---|---|---|
| dim_date | date_key | UTC date at the fact's grain. Mark as a date table and sort weekday name by weekday number. |
| dim_department | department_key | Current department. Key 0 means unassigned. |
| dim_agent | agent_key | Current agent. Key 0 means unassigned. |
| dim_priority | priority_key | Current priority. Sort its label by key. |
| dim_status | status_key | Current workflow status. |

For `fact_ticket` use creation date as the active relationship. Also create **inactive** date relationships to `first_response_date_key` and `resolved_date_key`. The supplied event-date measures activate those relationships where appropriate. Sort `year_month` in ascending order. Hide numeric relationship keys from report view after modeling.

| Fact | Grain | Active date | Notes |
|---|---|---|---|
| fact_ticket | One ticket | Created | Current queue and state, elapsed response and resolution time, original review gate. |
| fact_sla_event | One SLA event | Event record created | Status includes overdue open events at refresh. |
| fact_review | One human triage decision | Reviewed | Approval and override counts. |
| fact_prediction | One ticket/task prediction | Predicted | Confidence metrics and model version. |
| fact_feedback | One rated ticket | Submitted | Score from 1 to 5; comments excluded. |

The dimensions describe current ownership and status. A reassignment can change where older events appear. Treat these charts as operational cohorts rather than historical staff attribution. Ticket descriptions, customer identifiers, comment bodies, feedback text, and user emails are omitted from the star schema.

## 3. Add DAX

Open **Modeling → New measure** and paste each expression from [analytics/measures.dax](../analytics/measures.dax) individually. Format rate and coverage measures as percentages, counts as whole numbers, first-response and resolution measures with one decimal, and average feedback with one decimal. `SLA Compliance` divides measured compliant tickets by responded plus overdue unanswered tickets. Zero-denominator SLA rates remain blank. `Override Rate` and `Eligible at Intake` display zero with no applicable records to match the API. Classification accuracy requires an independently verified operational dataset and is absent from the reporting measures.

## 4. Build the pages

1. **Operations overview.** Add cards for Total Tickets, Open Tickets, Resolved Tickets, and Critical Tickets. Add a date-line chart for Total Tickets and a department bar chart for Open Tickets. Use date, department, priority and status slicers. Add a ticket-reference table with department, agent, priority, current status and expected response.
2. **Service performance.** Add SLA Compliance, Breached Tickets, Average First Response Minutes, and Average Resolution Hours. Add a stacked priority bar with Compliant Tickets and Breached Tickets. Add a UTC date trend using Responses by Response Date and Resolutions by Resolution Date. Add a detail table filtered to breached cases and include response due timestamps.
3. **Review and customer experience.** Add Reviews, Overrides, Override Rate, Eligible at Intake, Average Rating and Rating Coverage. Build a department chart for Overrides and a review-date trend. Add a prediction matrix by model version and task with Average Confidence. Label the eligibility rate as intake policy coverage.
4. Add a drill-through page using `fact_ticket[ticket_reference]` for present-state details. Use separate filtered event tables only when the drill context is explicitly passed through dimensions or reproduced with report filters. Keep dashboard audience internal.
5. For a local presentation, save the report in your own Desktop session. If publication is later approved, publish to an authorized workspace, configure credentials and refresh, and verify audience access against the privilege model.

## 5. Reconcile

With slicers cleared, compare total, resolved, critical, and SLA breach values against the API Overview and `reporting.fact_ticket`. Spot-check one ticket with a late public reply and one internal note. Check that `dim_date` is contiguous, keys are unique, each fact has matching dimension keys, and the count of reviews is unaffected by the four predictions generally recorded per ticket. [Reporting SQL](../backend/sql/reporting_star.sql) · [Integration checks](../backend/tests/test_postgres_workflow.py)
