"""Apply Alembic once and install minimum database runtime grants."""

import os
import secrets
import sys

from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

os.environ.setdefault('SUPPORTIQ_JWT_SECRET', secrets.token_urlsafe(48))

from app.core.config import settings

RUNTIME_ROLE = "supportiq_runtime"
LOCK = 4091401
GLOBAL_TABLES = (
    "organizations", "workspaces", "memberships", "users", "auth_sessions", "email_actions", "request_buckets",
)
TENANT_TABLES = (
    "departments", "agents", "customers", "ticket_categories", "sla_policies", "tickets", "ticket_assignments",
    "ticket_status_history", "ticket_comments", "ai_predictions", "human_review_decisions", "generated_responses",
    "knowledge_base_documents", "document_embeddings", "sla_events", "customer_feedback",
)


def main() -> None:
    runtime = make_url(os.environ["SUPPORTIQ_RUNTIME_DATABASE_URL"])
    admin = make_url(settings.database_url)
    if (runtime.username != RUNTIME_ROLE or not runtime.password or runtime.database != admin.database
        or runtime.host != admin.host or runtime.username == admin.username
        or runtime.query.get("sslmode") != "verify-full"):
        raise ValueError("Expected a separate TLS-verified runtime identity for this database")

    engine = create_engine(settings.database_url)
    with engine.connect() as guard:
        guard.execute(text("SELECT pg_advisory_lock(:lock)"), {"lock": LOCK})
        command.upgrade(Config("alembic.ini"), "head")
        with engine.begin() as connection:
            # Use driver composition for a DDL password literal. Do not print SQL or exception
            # details, and keep PostgreSQL DDL statement logging disabled for this job.
            with connection.connection.driver_connection.cursor() as cursor:
                cursor.execute("SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls "
                               "FROM pg_roles WHERE rolname = %s", (RUNTIME_ROLE,))
                current = cursor.fetchone()
                if current and current[0]:
                    raise RuntimeError("Existing runtime database identity has elevated privileges")
                action = sql.SQL("ALTER ROLE") if current else sql.SQL("CREATE ROLE")
                cursor.execute(sql.SQL("{} {} LOGIN PASSWORD {}")
                               .format(action, sql.Identifier(RUNTIME_ROLE), sql.Literal(runtime.password)))
                targets = sql.SQL(", ").join(sql.Identifier("public", table) for table in (*GLOBAL_TABLES, *TENANT_TABLES))
                role = sql.Identifier(RUNTIME_ROLE)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
                cursor.execute(sql.SQL("GRANT SELECT ON public.alembic_version, public.model_versions TO {}").format(role))
                cursor.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON {} TO {}").format(targets, role))
                cursor.execute(sql.SQL("GRANT SELECT, INSERT ON public.audit_logs TO {}").format(role))
                cursor.execute(sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {}").format(role))
        guard.execute(text("SELECT pg_advisory_unlock(:lock)"), {"lock": LOCK})
    engine.dispose()
    print("Alembic migration and runtime grants completed.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Database release failed: {type(exc).__name__}", file=sys.stderr)
        raise SystemExit(1)
