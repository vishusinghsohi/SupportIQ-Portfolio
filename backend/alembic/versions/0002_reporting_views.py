"""Add read-only analytics views for governed reporting."""

from pathlib import Path

from alembic import op


revision = "0002_reporting_views"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def _sql() -> str:
    candidates = (
        Path(__file__).resolve().parents[3] / "analytics" / "sql" / "reporting_views.sql",
        Path(__file__).resolve().parents[2] / "sql" / "reporting_views.sql",
    )
    for path in candidates:
        if path.exists():
            return path.read_text(encoding="utf-8")
    raise FileNotFoundError("The reviewed reporting_views.sql file is not packaged with the migration")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # The reporting SQL is intentionally PostgreSQL-specific because the
        # local operational stack uses PostgreSQL/pgvector.
        for statement in _sql().split(";\n"):
            statement = statement.strip()
            if statement:
                bind.exec_driver_sql(statement)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("DROP SCHEMA IF EXISTS analytics CASCADE")
