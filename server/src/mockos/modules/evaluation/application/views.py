"""Application-level read models returned to the api layer (mapped to ``api/schemas.py``)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.evaluation.domain.models import ThoughtKind
from mockos.modules.evaluation.domain.report import (
    AnnotatedTurn,
    MomentOfLoss,
    Radar,
    ReportMetrics,
    ReportNarrative,
)
from mockos.shared.types import InterviewMode, JobStatus, ThoughtAgent


class _View(BaseModel):
    model_config = ConfigDict(frozen=True)


class ReportView(_View):
    session_id: UUID
    status: JobStatus
    metrics: ReportMetrics | None = None
    radar: Radar | None = None
    moment_of_loss: MomentOfLoss | None = None
    narrative: ReportNarrative | None = None
    annotated_transcript: list[AnnotatedTurn] | None = None
    shared: bool = False
    history_incomplete: bool = False


class ThoughtEventView(_View):
    t_ms: int
    agent: ThoughtAgent
    kind: ThoughtKind
    trigger: str
    internal_reasoning: str
    target_claim: str | None = None
    metrics: dict[str, float] = Field(default_factory=dict)


class GhostView(_View):
    session_id: UUID
    transcript: list[AnnotatedTurn]
    thought_events: list[ThoughtEventView]
    moment_of_loss_t_ms: int | None


class ShareView(_View):
    url: str
    shared_at: datetime


class SharedReportView(_View):
    candidate_first_name: str | None
    mode: InterviewMode
    company_slug: str | None
    status: JobStatus
    metrics: ReportMetrics | None = None
    radar: Radar | None = None
    moment_of_loss: MomentOfLoss | None = None
    narrative: ReportNarrative | None = None
    annotated_transcript: list[AnnotatedTurn] | None = None
