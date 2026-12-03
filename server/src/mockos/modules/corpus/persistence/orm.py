"""corpus tables (schema ``corpus``). See docs/DATABASE.md §3.5."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, ForeignKey, Index, Integer, SmallInteger, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from mockos.shared.db import CORPUS_SCHEMA, Base, pg_enum
from mockos.shared.types import Branch, ContributionStatus, Difficulty, SourceKind

TZ = TIMESTAMP(timezone=True)
EMBEDDING_DIMS = 1536  # must match the migration; Settings.EMBEDDING_DIMENSIONS


class CompanyRow(Base):
    __tablename__ = "companies"
    __table_args__ = ({"schema": CORPUS_SCHEMA},)

    slug: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    tracks: Mapped[list[str]] = mapped_column(ARRAY(Text))
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB)


class QuestionRow(Base):
    __tablename__ = "questions"
    __table_args__ = (
        Index("ix_questions_filter", "company_slug", "round_type", "difficulty"),
        Index(
            "ix_questions_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        {"schema": CORPUS_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_slug: Mapped[str | None] = mapped_column(ForeignKey("corpus.companies.slug"))
    branch: Mapped[Branch | None] = mapped_column(pg_enum(Branch, "branch"))
    round_type: Mapped[str] = mapped_column(Text)
    topic: Mapped[str] = mapped_column(Text)
    difficulty: Mapped[Difficulty] = mapped_column(pg_enum(Difficulty, "difficulty"))
    prompt: Mapped[str] = mapped_column(Text)
    reference_notes: Mapped[str | None] = mapped_column(Text)
    source: Mapped[SourceKind] = mapped_column(pg_enum(SourceKind, "source_kind", CORPUS_SCHEMA))
    verified: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    frequency: Mapped[int] = mapped_column(Integer, server_default="1", default=1)
    year: Mapped[int | None] = mapped_column(SmallInteger)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMS))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class ContributionRow(Base):
    __tablename__ = "contributions"
    __table_args__ = ({"schema": CORPUS_SCHEMA},)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("auth.users.id", ondelete="SET NULL"), index=True
    )
    company_slug: Mapped[str | None] = mapped_column(Text)
    round_type: Mapped[str | None] = mapped_column(Text)
    raw_text: Mapped[str] = mapped_column(Text)
    assessment: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[ContributionStatus] = mapped_column(
        pg_enum(ContributionStatus, "contribution_status", CORPUS_SCHEMA)
    )
    gift_code: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[UUID | None] = mapped_column()
    reviewed_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class SessionDerivedRow(Base):
    __tablename__ = "session_derived"
    __table_args__ = ({"schema": CORPUS_SCHEMA},)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    source_ref: Mapped[UUID] = mapped_column()  # random, deliberately NOT the session id
    company_slug: Mapped[str | None] = mapped_column(Text)
    branch: Mapped[Branch | None] = mapped_column(pg_enum(Branch, "branch"))
    scrubbed_qa: Mapped[list[Any]] = mapped_column(JSONB)
    verified: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class QuestionExposureRow(Base):
    """Questions asked to a user, to exclude repeats within RAG_EXCLUDE_ASKED_DAYS."""

    __tablename__ = "question_exposures"
    __table_args__ = ({"schema": CORPUS_SCHEMA},)

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("auth.users.id", ondelete="CASCADE"), primary_key=True
    )
    question_id: Mapped[UUID] = mapped_column(
        ForeignKey("corpus.questions.id", ondelete="CASCADE"), primary_key=True
    )
    asked_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
