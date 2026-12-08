"""Sentence Transformer indexing and exact pgvector cosine retrieval."""

import argparse
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import SessionLocal, set_scope
from app.models import KnowledgeBaseDocument

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"
MODEL_KEY = f"{MODEL_NAME}@{MODEL_REVISION}"


@dataclass(frozen=True)
class Source:
    public_id: str
    title: str
    passage: str


@lru_cache(maxsize=1)
def encoder():
    from sentence_transformers import SentenceTransformer

    packaged = Path("/opt/encoder-cache/hub")
    if packaged.is_dir():
        return SentenceTransformer(MODEL_NAME, revision=MODEL_REVISION, device="cpu", trust_remote_code=False,
                                   cache_folder=str(packaged), local_files_only=True)
    return SentenceTransformer(MODEL_NAME, revision=MODEL_REVISION, device="cpu", trust_remote_code=False)


def _vector(values) -> str:
    if len(values) != 384 or not all(isfinite(value) for value in values) or not any(values):
        raise ValueError("Invalid MiniLM embedding")
    return "[" + ",".join(str(float(value)) for value in values) + "]"


def _chunks(content: str, tokenizer) -> list[str]:
    tokens = tokenizer.encode(content, add_special_tokens=False)
    # Leave space below MiniLM's 256-token limit for the title and category.
    return [
        tokenizer.decode(tokens[start:start + 176], skip_special_tokens=True)
        for start in range(0, len(tokens), 144)
    ]


def index_documents(db: Session, document_id: int | None = None, *, preserve_rows: bool = False) -> int:
    if db.get_bind().dialect.name != "postgresql":
        raise ValueError("Semantic indexing requires PostgreSQL with pgvector")
    organization_id = db.info.get("organization_id", 1)
    set_scope(db, organization_id)
    model = encoder()
    db.execute(text("SELECT pg_advisory_xact_lock(32849, :org)"), {"org": organization_id})
    query = select(KnowledgeBaseDocument).where(
        KnowledgeBaseDocument.organization_id == organization_id,
        KnowledgeBaseDocument.fictional_demo.is_(organization_id == 1),
    )
    if document_id is not None:
        query = query.where(KnowledgeBaseDocument.id == document_id)
    documents = db.scalars(query).all()
    statement = """
        INSERT INTO document_embeddings
            (organization_id, document_id, chunk_text, chunk_index, semantic_embedding, embedding_model, document_revision)
        VALUES (:org, :document, :passage, :position, CAST(:embedding AS vector), :model, :revision)
    """
    if preserve_rows:
        statement += """
            ON CONFLICT (document_id, embedding_model, chunk_index) WHERE embedding_model IS NOT NULL
            DO UPDATE SET chunk_text = EXCLUDED.chunk_text, semantic_embedding = EXCLUDED.semantic_embedding,
                          document_revision = EXCLUDED.document_revision
            WHERE document_embeddings.organization_id = EXCLUDED.organization_id
        """
    else:
        # Replace this model's index in one transaction, preserving legacy rows.
        db.execute(text("""DELETE FROM document_embeddings
                           WHERE organization_id = :org AND embedding_model = :model
                             AND (CAST(:document AS integer) IS NULL OR document_id = :document)"""),
                   {"org": organization_id, "model": MODEL_KEY, "document": document_id})
    insert = text(statement)
    count = 0
    for document in documents:
        chunks = _chunks(document.content, model.tokenizer)
        if not chunks:
            continue
        texts = [f"{document.title[:200]} {document.category[:80]}: {chunk}" for chunk in chunks]
        embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        db.execute(insert, [
            {"org": organization_id, "document": document.id, "passage": chunk, "position": position, "embedding": _vector(values),
             "model": MODEL_KEY, "revision": document.updated_at}
            for position, (chunk, values) in enumerate(zip(chunks, embeddings, strict=True))
        ])
        count += len(chunks)
    return count


def semantic_sources(db: Session, question: str) -> list[Source]:
    if db.get_bind().dialect.name != "postgresql":
        raise ValueError("Semantic search requires PostgreSQL with pgvector")
    organization_id = db.info.get("organization_id", 1)
    set_scope(db, organization_id)
    with db.begin_nested():
        indexed = db.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM document_embeddings e
                JOIN knowledge_base_documents d ON d.id = e.document_id
                WHERE e.embedding_model = :model AND e.document_revision = d.updated_at AND e.organization_id = :org AND d.organization_id = :org AND d.fictional_demo = :demo
            )
        """), {"model": MODEL_KEY, "org": organization_id, "demo": organization_id == 1})
        if not indexed:
            raise ValueError("No current documents indexed")
        embedding = _vector(encoder().encode([question], normalize_embeddings=True, show_progress_bar=False)[0])
        rows = db.execute(text("""
            SELECT d.public_id, d.title, e.chunk_text AS passage
            FROM document_embeddings e
            JOIN knowledge_base_documents d ON d.id = e.document_id
            WHERE e.embedding_model = :model AND e.document_revision = d.updated_at AND e.organization_id = :org AND d.organization_id = :org AND d.fictional_demo = :demo
              AND e.semantic_embedding <=> CAST(:embedding AS vector) <= :distance
            ORDER BY e.semantic_embedding <=> CAST(:embedding AS vector), d.id, e.chunk_index
            LIMIT 4
        """), {"model": MODEL_KEY, "org": organization_id, "demo": organization_id == 1, "embedding": embedding, "distance": 1 - settings.rag_min_similarity})
        return [Source(**row) for row in rows.mappings()]


def main() -> None:
    parser = argparse.ArgumentParser(description="Index one SupportIQ knowledge base")
    parser.add_argument("--organization", type=int, required=settings.environment == "production", default=1)
    args = parser.parse_args()
    with SessionLocal.begin() as db:
        set_scope(db, args.organization)
        count = index_documents(db)
    print(f"Indexed {count} passages with {MODEL_KEY}")


if __name__ == "__main__":
    main()
