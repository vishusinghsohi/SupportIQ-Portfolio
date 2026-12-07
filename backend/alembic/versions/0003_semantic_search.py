"""Add the MiniLM vector index without changing the legacy 1536-dimensional column."""

from alembic import op

revision = "0003_semantic_search"
down_revision = "0002_reporting_views"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    bind.exec_driver_sql("""
        ALTER TABLE document_embeddings
            ADD COLUMN semantic_embedding vector(384),
            ADD COLUMN embedding_model text,
            ADD COLUMN document_revision timestamptz
    """)
    bind.exec_driver_sql("""
        CREATE UNIQUE INDEX uq_semantic_document_chunk
        ON document_embeddings (document_id, embedding_model, chunk_index)
        WHERE embedding_model IS NOT NULL
    """)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("DROP INDEX uq_semantic_document_chunk")
        bind.exec_driver_sql("""
            ALTER TABLE document_embeddings DROP COLUMN semantic_embedding,
                DROP COLUMN embedding_model, DROP COLUMN document_revision
        """)
