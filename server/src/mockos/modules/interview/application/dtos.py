"""Result DTOs returned by ``InterviewService`` to the API layer (which maps them to schemas)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.modules.interview.application.ports import IceServerConfig
from mockos.shared.types import (
    AgentId,
    Branch,
    FocusTopic,
    InterviewMode,
    Phase,
    SessionStatus,
    Speaker,
)


class _Dto(BaseModel):
    model_config = ConfigDict(frozen=True)


class ModeInfoDto(_Dto):
    mode: InterviewMode
    label: str
    agents: list[AgentId]
    min_minutes: int
    max_minutes: int
    focus_topics: list[FocusTopic]
    requires_company: bool


class CompanyInfoDto(_Dto):
    slug: str
    name: str
    tracks: list[str]
    branches: list[Branch]


class ModesDto(_Dto):
    modes: list[ModeInfoDto]
    companies: list[CompanyInfoDto]
    branches: list[Branch]


class CreatedSessionDto(_Dto):
    session_id: UUID
    ice_servers: list[IceServerConfig]
    expires_at: datetime


class ResumedSessionDto(CreatedSessionDto):
    resumed_from_ms: int


class SessionSummaryDto(_Dto):
    id: UUID
    mode: InterviewMode
    company_slug: str | None
    branch: Branch
    status: SessionStatus
    created_at: datetime
    duration_ms: int | None


class SessionPageDto(_Dto):
    items: list[SessionSummaryDto]
    next_cursor: str | None


class SessionDetailDto(_Dto):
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


class TranscriptSegmentDto(_Dto):
    seq: int
    speaker: Speaker
    text: str
    start_ms: int
    end_ms: int
    interrupted: bool
    phase: Phase


class TranscriptDto(_Dto):
    session_id: UUID
    segments: list[TranscriptSegmentDto]


class SessionLatencyDto(_Dto):
    session_id: UUID
    created_at: datetime
    turns: int
    p50_ms: float | None
    p95_ms: float | None
    speculation_hit_rate: float | None


class LatencyStatsDto(_Dto):
    sessions: int
    p50_ms: float | None
    p95_ms: float | None
    speculation_hit_rate: float | None
    items: list[SessionLatencyDto]


class ActiveCountDto(_Dto):
    active: int
    capacity: int
