from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import ForeignKey, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker, with_loader_criteria
from sqlalchemy.pool import StaticPool

from app.core.config import settings


class Base(DeclarativeBase):
    pass


class TenantOwned:
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)


def _postgres_scope(connection, organization_id: int) -> None:
    connection.execute(text("SELECT set_config('supportiq.organization_id', :value, true)"),
                       {"value": str(organization_id)})


def set_scope(db: Session, organization_id: int) -> None:
    # A Session belongs to one principal/workspace per request. Re-scope only using
    # a fresh Session to avoid reusing prior tenant objects from its identity map.
    previous = db.info.get("organization_id")
    if previous is not None and previous != organization_id:
        raise RuntimeError("Cannot switch organizations on a live session")
    db.info["organization_id"] = organization_id
    if db.in_transaction() and db.get_bind().dialect.name == "postgresql":
        _postgres_scope(db.connection(), organization_id)


@event.listens_for(Session, "after_begin")
def _restore_postgres_scope(session, transaction, connection):
    organization_id = session.info.get("organization_id")
    if organization_id is not None and not transaction.nested and connection.dialect.name == "postgresql":
        _postgres_scope(connection, organization_id)


@event.listens_for(Session, "do_orm_execute")
def _scope_orm(execute_state):
    organization_id = execute_state.session.info.get("organization_id")
    if organization_id is not None and execute_state.is_orm_statement:
        execute_state.statement = execute_state.statement.options(with_loader_criteria(
            TenantOwned, lambda row: row.organization_id == organization_id, include_aliases=True,
        ))


@event.listens_for(Session, "before_flush")
def _scope_new_records(session, *_):
    scope = session.info.get("organization_id")
    for row in session.new:
        if isinstance(row, TenantOwned):
            if scope is None:
                raise RuntimeError("Tenant writes require an explicit organization")
            if row.organization_id is not None and row.organization_id != scope:
                raise RuntimeError("Tenant write is outside the active organization")
            row.organization_id = scope


engine_kwargs: dict[str, object] = {"pool_pre_ping": True, "hide_parameters": True}
if settings.database_url.startswith("sqlite"):
    engine_kwargs["connect_args"] = {"check_same_thread": False}
    if ":memory:" in settings.database_url:
        engine_kwargs["poolclass"] = StaticPool
else:
    engine_kwargs.update(
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
    )

engine = create_engine(settings.database_url, **engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
