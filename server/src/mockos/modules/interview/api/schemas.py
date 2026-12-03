"""interview HTTP schemas (API.md §2 interview)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import (
    AgentId,
    Branch,
    FocusTopic,
    InterviewMode,
    Phase,
    SessionStatus,
    Speaker,
)


class _Schema(BaseModel):
    model_config = ConfigDict(frozen=True)


class ModeInfo(_Schema):
    mode: InterviewMode
    label: str
    agents: list[AgentId]
    min_minutes: int
    max_minutes: int
    focus_topics: list[FocusTopic] = Field(default_factory=list)
    requires_company: bool = False


class CompanyInfo(_Schema):
    slug: str
    name: str
    tracks: list[str]
    branches: list[Branch]


class ModesResponse(_Schema):
    modes: list[ModeInfo]
    companies: list[CompanyInfo]
    branches: list[Branch]


class CreateSessionRequest(_Schema):
    mode: InterviewMode
    company_slug: str | None = Field(default=None, max_length=64)
    branch: Branch
    focus_topic: FocusTopic | None = None


class IceServer(_Schema):
    urls: list[str]
    username: str | None = None
    credential: str | None = None


class CreateSessionResponse(_Schema):
    session_id: UUID
    ice_servers: list[IceServer]
    expires_at: datetime


class ResumeSessionResponse(_Schema):
    session_id: UUID
    ice_servers: list[IceServer]
    expires_at: datetime
    resumed_from_ms: int


class SessionSummary(_Schema):
    id: UUID
    mode: InterviewMode
    company_slug: str | None
    branch: Branch
    status: SessionStatus
    created_at: datetime
    duration_ms: int | None


class SessionPage(_Schema):
    items: list[SessionSummary]
    next_cursor: str | None


class SessionDetail(_Schema):
    id: UUID
    mode: InterviewMode
    focus_topic: FocusTopic | None
    company_slug: str | None
    branch: Branch
    status: SessionStatus
    phase: Phase | None
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    duration_ms: int | None
    expires_at: datetime | None
    can_resume: bool


class TranscriptSegment(_Schema):
    seq: int
    speaker: Speaker
    text: str
    start_ms: int
    end_ms: int
    interrupted: bool
    phase: Phase


class TranscriptResponse(_Schema):
    session_id: UUID
    segments: list[TranscriptSegment]


class SessionLatency(_Schema):
    session_id: UUID
    created_at: datetime
    turns: int
    p50_ms: float | None
    p95_ms: float | None
    speculation_hit_rate: float | None


class LatencyStatsResponse(_Schema):
    sessions: int
    p50_ms: float | None
    p95_ms: float | None
    speculation_hit_rate: float | None
    items: list[SessionLatency]


class ActiveSessionCount(_Schema):
    active: int
    capacity: int
