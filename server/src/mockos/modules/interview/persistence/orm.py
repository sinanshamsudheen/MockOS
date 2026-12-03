"""interview tables (schema ``app``); ``interview_sessions`` is the shared aggregate root.
See docs/DATABASE.md §3.2."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from mockos.shared.db import APP_SCHEMA, Base, pg_enum
from mockos.shared.types import Branch, InterviewMode, Phase, SessionStatus, Speaker

TZ = TIMESTAMP(timezone=True)


class InterviewSessionRow(Base):
    __tablename__ = "interview_sessions"
    __table_args__ = (
        Index("ix_interview_sessions_user_created", "user_id", "created_at"),
        {"schema": APP_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("auth.users.id", ondelete="CASCADE"))
    mode: Mapped[InterviewMode] = mapped_column(pg_enum(InterviewMode, "interview_mode"))
    focus_topic: Mapped[str | None] = mapped_column(Text)
    company_slug: Mapped[str | None] = mapped_column(Text)
    branch: Mapped[Branch] = mapped_column(pg_enum(Branch, "branch"))
    status: Mapped[SessionStatus] = mapped_column(pg_enum(SessionStatus, "session_status"))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    started_at: Mapped[datetime | None] = mapped_column(TZ)
    ended_at: Mapped[datetime | None] = mapped_column(TZ)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    latency_stats: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    corpus_eligible: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class SessionCheckpointRow(Base):
    __tablename__ = "session_state_checkpoints"
    __table_args__ = ({"schema": APP_SCHEMA},)

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("app.interview_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[dict[str, Any]] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(TZ)


class TranscriptSegmentRow(Base):
    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint("session_id", "seq", name="uq_transcript_segments_session_seq"),
        {"schema": APP_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("app.interview_sessions.id", ondelete="CASCADE")
    )
    seq: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[Speaker] = mapped_column(pg_enum(Speaker, "speaker"))
    text: Mapped[str] = mapped_column(Text)
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    interrupted: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    words: Mapped[bytes | None] = mapped_column(LargeBinary)
    phase: Mapped[Phase] = mapped_column(pg_enum(Phase, "phase"))
