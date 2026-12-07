"""Add a governed, PII-minimized Power BI schema."""

from pathlib import Path

from alembic import op

revision = "0004_reporting_star"
down_revision = "0003_semantic_search"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        sql = Path(__file__).resolve().parents[2] / "sql" / "reporting_star.sql"
        bind.exec_driver_sql(sql.read_text(encoding="utf-8"))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        sql = Path(__file__).resolve().parents[2] / "sql" / "reporting_views.sql"
        legacy = sql.read_text(encoding="utf-8").split("CREATE OR REPLACE VIEW analytics.sla_performance AS", 1)[1]
        bind.exec_driver_sql("CREATE OR REPLACE VIEW analytics.sla_performance AS" + legacy)
        bind.exec_driver_sql("DROP SCHEMA reporting CASCADE")
