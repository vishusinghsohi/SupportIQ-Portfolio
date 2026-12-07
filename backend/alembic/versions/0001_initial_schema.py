"""Create the SupportIQ operational schema.

The declarative metadata is the single source of truth for this first
portfolio migration. Future schema changes should be generated as explicit
Alembic operations and reviewed before they are applied to shared data.
"""

from alembic import op

from app.db import Base
from app import models  # noqa: F401 - registers all mapped tables


revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql(
            "ALTER TABLE document_embeddings ADD COLUMN IF NOT EXISTS embedding VECTOR(1536)"
        )


def downgrade() -> None:
    # Downgrade is intentionally explicit and destructive. It is not used by
    # the local startup path and must never be run against a shared volume
    # without an approved backup and change record.
    Base.metadata.drop_all(bind=op.get_bind())
