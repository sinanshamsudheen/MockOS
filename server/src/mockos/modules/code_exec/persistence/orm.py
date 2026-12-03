"""code_exec tables (schema ``app``). See docs/DATABASE.md §3.4."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Integer, SmallInteger, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, REAL, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from mockos.shared.db import APP_SCHEMA, Base, pg_enum
from mockos.shared.types import Difficulty, SubmissionKind, SubmissionStatus

TZ = TIMESTAMP(timezone=True)
_SESSION_FK = "app.interview_sessions.id"


class CodingProblemRow(Base):
    __tablename__ = "coding_problems"
    __table_args__ = ({"schema": APP_SCHEMA},)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    statement_md: Mapped[str] = mapped_column(Text)
    difficulty: Mapped[Difficulty] = mapped_column(pg_enum(Difficulty, "difficulty"))
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}", default=list)
    company_slugs: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}", default=list)
    starter_code: Mapped[dict[str, str]] = mapped_column(JSONB)
    time_limit_ms: Mapped[int] = mapped_column(Integer, server_default="2000", default=2000)
    memory_limit_mb: Mapped[int] = mapped_column(Integer, server_default="256", default=256)
    expected_complexity: Mapped[str | None] = mapped_column(Text)
    checker: Mapped[str] = mapped_column(Text, server_default="exact", default="exact")
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class CodingTestCaseRow(Base):
    __tablename__ = "coding_test_cases"
    __table_args__ = ({"schema": APP_SCHEMA},)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    problem_id: Mapped[UUID] = mapped_column(
        ForeignKey("app.coding_problems.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(Text)
    stdin: Mapped[str] = mapped_column(Text)
    expected: Mapped[str] = mapped_column(Text)
    is_hidden: Mapped[bool] = mapped_column(Boolean)
    weight: Mapped[float] = mapped_column(REAL, server_default="1", default=1.0)
    size_class: Mapped[int | None] = mapped_column(SmallInteger)


class CodeSubmissionRow(Base):
    __tablename__ = "code_submissions"
    __table_args__ = ({"schema": APP_SCHEMA},)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey(_SESSION_FK, ondelete="CASCADE"), index=True
    )
    problem_id: Mapped[UUID] = mapped_column(ForeignKey("app.coding_problems.id"))
    kind: Mapped[SubmissionKind] = mapped_column(pg_enum(SubmissionKind, "submission_kind"))
    status: Mapped[SubmissionStatus] = mapped_column(
        pg_enum(SubmissionStatus, "submission_status"),
        server_default="queued",
        default=SubmissionStatus.QUEUED,
    )
    language: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    passed: Mapped[int | None] = mapped_column(Integer)
    total: Mapped[int | None] = mapped_column(Integer)
    t_ms: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class SessionProblemRow(Base):
    """Which problem is assigned to a session's coding phase (one per session)."""

    __tablename__ = "session_problems"
    __table_args__ = ({"schema": APP_SCHEMA},)

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey(_SESSION_FK, ondelete="CASCADE"), primary_key=True
    )
    problem_id: Mapped[UUID] = mapped_column(ForeignKey("app.coding_problems.id"))
    assigned_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
