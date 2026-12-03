"""Async SQLAlchemy engine/session factory and the declarative ``Base``.

ORM models live in each module's ``persistence/orm.py`` and subclass ``Base``.
``auth.users`` is declared here (Supabase-owned, read-only reference) so foreign keys
resolve; Alembic never creates or alters it (see ``migrations/env.py``).
"""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Column, Enum, MetaData, Table, Uuid
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

APP_SCHEMA = "app"
CORPUS_SCHEMA = "corpus"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


auth_users = Table("users", Base.metadata, Column("id", Uuid, primary_key=True), schema="auth")

SessionFactory = async_sessionmaker[AsyncSession]


def normalize_db_url(url: str) -> str:
    """Force the asyncpg driver for plain ``postgres://``/``postgresql://`` URLs."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix) :]
    return url


def create_engine(
    url: str,
    *,
    pool_size: int = 5,
    max_overflow: int = 5,
    statement_cache_size: int | None = None,
) -> AsyncEngine:
    connect_args: dict[str, object] = {}
    if statement_cache_size is not None:
        connect_args["statement_cache_size"] = statement_cache_size
    return create_async_engine(
        normalize_db_url(url),
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        connect_args=connect_args,
        # Failed statements would otherwise echo bound values (transcript, code) into logs.
        hide_parameters=True,
    )


def create_session_factory(engine: AsyncEngine) -> SessionFactory:
    return async_sessionmaker(engine, expire_on_commit=False)


def pg_enum(enum_cls: type[StrEnum], name: str, schema: str = APP_SCHEMA) -> Enum:
    """Postgres enum column type bound to a ``StrEnum``; types are created by migrations."""
    return Enum(
        enum_cls,
        name=name,
        schema=schema,
        values_callable=lambda e: [m.value for m in e],
        create_type=False,
        native_enum=True,
    )
