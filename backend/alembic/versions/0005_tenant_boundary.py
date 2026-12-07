"""Add an organization boundary without changing existing operational IDs."""

import sqlalchemy as sa
from alembic import op

from app.models.accounts import AuthSession, EmailAction, Membership, Organization, RequestBucket, Workspace

revision = "0005_tenant_boundary"
down_revision = "0004_reporting_star"
branch_labels = None
depends_on = None

TENANT_TABLES = (
    "departments", "agents", "customers", "ticket_categories", "sla_policies", "tickets",
    "ticket_assignments", "ticket_status_history", "ticket_comments", "ai_predictions",
    "human_review_decisions", "generated_responses", "knowledge_base_documents", "document_embeddings",
    "sla_events", "customer_feedback", "audit_logs", "ingestion_runs",
)
TENANT_UNIQUES = {
    "departments": ("uq_departments_org_name", ["name"]),
    "agents": ("uq_agents_org_user", ["user_id"]),
    "customers": ("uq_customers_org_email", ["email"]),
    "ticket_categories": ("uq_categories_org_name", ["name"]),
    "sla_policies": ("uq_sla_org_priority_version", ["priority", "version"]),
    "tickets": ("uq_tickets_org_public_id", ["public_id"]),
    "knowledge_base_documents": ("uq_documents_org_public_id", ["public_id"]),
}


def upgrade() -> None:
    bind = op.get_bind()
    postgres = bind.dialect.name == "postgresql"
    for model in (Organization, Workspace, Membership, AuthSession, EmailAction, RequestBucket):
        model.__table__.create(bind, checkfirst=True)

    bind.exec_driver_sql("""
        INSERT INTO organizations (id, name, legacy, created_at)
        VALUES (1, 'Local demonstration', TRUE, CURRENT_TIMESTAMP)
        ON CONFLICT (id) DO NOTHING
    """)
    bind.exec_driver_sql("""
        INSERT INTO workspaces (organization_id, slug, name)
        VALUES (1, 'default', 'Demo workspace')
        ON CONFLICT (organization_id, slug) DO NOTHING
    """)
    if postgres:
        bind.exec_driver_sql("SELECT setval(pg_get_serial_sequence('organizations', 'id'), (SELECT MAX(id) FROM organizations))")

    inspector = sa.inspect(bind)
    for table in TENANT_TABLES:
        if "organization_id" not in {item["name"] for item in inspector.get_columns(table)}:
            op.add_column(table, sa.Column("organization_id", sa.Integer(), nullable=False, server_default="1"))
            op.create_index(f"ix_{table}_organization_id", table, ["organization_id"])
            if postgres:
                op.alter_column(table, "organization_id", server_default=None)
                op.create_foreign_key(f"fk_{table}_tenant", table, "organizations", ["organization_id"], ["id"])

        if postgres and table in TENANT_UNIQUES:
            constraint, legacy_columns = TENANT_UNIQUES[table]
            uniques = inspector.get_unique_constraints(table)
            for unique in uniques:
                if unique["column_names"] == legacy_columns:
                    op.drop_constraint(unique["name"], table, type_="unique")
            for index in inspector.get_indexes(table):
                if index["unique"] and index["column_names"] == legacy_columns and not index.get("duplicates_constraint"):
                    op.drop_index(index["name"], table_name=table)
            if constraint not in {row["name"] for row in uniques}:
                op.create_unique_constraint(constraint, table, ["organization_id", *legacy_columns])

    if not postgres:
        # SQLite is a local single-workspace demonstration profile.
        return

    for table in TENANT_TABLES:
        op.create_unique_constraint(f"uq_{table}_tenant_id", table, ["organization_id", "id"])

    # Preserve existing identity keys and referential actions. These additional
    # constraints reject a child linked to a different organization's parent.
    tenant_tables = set(TENANT_TABLES)
    for table in TENANT_TABLES:
        for fk in inspector.get_foreign_keys(table):
            target = fk["referred_table"]
            columns = fk["constrained_columns"]
            if target in tenant_tables and fk["referred_columns"] == ["id"] and len(columns) == 1:
                column = columns[0]
                op.create_foreign_key(f"fk_{table}_{column}_tenant", table, target,
                                      ["organization_id", column], ["organization_id", "id"],
                                      deferrable=True, initially="DEFERRED")

    for table in TENANT_TABLES:
        bind.exec_driver_sql(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        bind.exec_driver_sql(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        bind.exec_driver_sql(f"""
            CREATE POLICY tenant_boundary ON {table}
            USING (organization_id = NULLIF(current_setting('supportiq.organization_id', true), '')::integer)
            WITH CHECK (organization_id = NULLIF(current_setting('supportiq.organization_id', true), '')::integer)
        """)

    # The star schema grants no access to the legacy analytics schema.
    bind.exec_driver_sql("""
        CREATE OR REPLACE VIEW reporting.dim_priority AS
        SELECT * FROM (VALUES (1,'Critical'),(2,'High'),(3,'Medium'),(4,'Low')) p(priority_key,priority_name)
    """)
    bind.exec_driver_sql("""
        CREATE OR REPLACE VIEW reporting.dim_status AS
        SELECT * FROM (VALUES (1,'New'),(2,'AI Triaged'),(3,'Human Review'),(4,'Assigned'),
          (5,'In Progress'),(6,'Pending Customer'),(7,'Resolved'),(8,'Closed'),(9,'Reopened'),(10,'Escalated'))
          s(status_key,status_name)
    """)
    views = inspector.get_view_names(schema="reporting")
    for view in views:
        bind.exec_driver_sql(f"ALTER VIEW reporting.{view} SET (security_invoker = true)")
    for view in inspector.get_view_names(schema="analytics"):
        bind.exec_driver_sql(f"ALTER VIEW analytics.{view} SET (security_invoker = true)")


def downgrade() -> None:
    raise RuntimeError("Tenant merges cannot be downgraded safely. Restore a reviewed pre-migration snapshot.")
