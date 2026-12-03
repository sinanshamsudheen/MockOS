"""evaluation tables (schema ``app``). See docs/DATABASE.md §3.3."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB, REAL, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from mockos.shared.db import APP_SCHEMA, Base, pg_enum
from mockos.shared.types import AnswerColor, JobStatus, ThoughtAgent

TZ = TIMESTAMP(timezone=True)
_SESSION_FK = "app.interview_sessions.id"


class TurnScoreRow(Base):
    __tablename__ = "turn_scores"
    __table_args__ = ({"schema": APP_SCHEMA},)

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey(_SESSION_FK, ondelete="CASCADE"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    quality: Mapped[float] = mapped_column(REAL)
    comfort: Mapped[float] = mapped_column(REAL)
    technical: Mapped[float | None] = mapped_column(REAL)
    clarity: Mapped[float | None] = mapped_column(REAL)
    completeness: Mapped[float | None] = mapped_column(REAL)
    acoustic_confidence: Mapped[float | None] = mapped_column(REAL)
    color: Mapped[AnswerColor] = mapped_column(pg_enum(AnswerColor, "answer_color"))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ThoughtEventRow(Base):
    __tablename__ = "thought_events"
    __table_args__ = (
        Index("ix_thought_events_session_t", "session_id", "t_ms"),
        {"schema": APP_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey(_SESSION_FK, ondelete="CASCADE"))
    t_ms: Mapped[int] = mapped_column(Integer)
    agent: Mapped[ThoughtAgent] = mapped_column(pg_enum(ThoughtAgent, "agent_id"))
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ReportRow(Base):
    __tablename__ = "reports"
    __table_args__ = ({"schema": APP_SCHEMA},)

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey(_SESSION_FK, ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[JobStatus] = mapped_column(pg_enum(JobStatus, "job_status"))
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    radar: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    moment_of_loss: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    narrative: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    annotated_transcript: Mapped[list[Any] | None] = mapped_column(JSONB)
    share_token: Mapped[str | None] = mapped_column(Text, unique=True)
    shared_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now(), onupdate=func.now())
