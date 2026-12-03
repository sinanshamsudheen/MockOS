"""evaluation HTTP schemas: X-Ray report, Ghost Mode, share links (API.md §2 evaluation)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import (
    AgentId,
    AnswerColor,
    InterviewMode,
    JobStatus,
    Phase,
    Speaker,
    ThoughtAgent,
)

RadarAxisName = Literal[
    "technical_depth",
    "problem_decomposition",
    "communication_clarity",
    "pressure_handling",
    "cultural_fit",
    "structured_thinking",
]
ThoughtKind = Literal[
    "route",
    "interrupt",
    "interrupt_deferred",
    "pivot",
    "probe",
    "code_followup",
    "quality_drop",
    "phase_change",
    "observation",
]


class _Schema(BaseModel):
    model_config = ConfigDict(frozen=True)


class FillerCount(_Schema):
    phrase: str
    count: int


class ReportMetrics(_Schema):
    confidence_score: float = Field(ge=0, le=1)
    filler_count: int
    fillers: list[FillerCount]
    technical_accuracy_pct: float = Field(ge=0, le=100)
    pace_wpm: float
    pace_wpm_variance: float
    pace_target_min_wpm: int
    pace_target_max_wpm: int
    pause_count: int
    avg_pause_ms: float
    longest_pause_ms: int
    hesitation_count: int


class RadarAxis(_Schema):
    axis: RadarAxisName
    score: float = Field(ge=0, le=1)
    baseline: float = Field(ge=0, le=1)
    justification: str


class Radar(_Schema):
    axes: list[RadarAxis]
    baseline_label: str


class MomentOfLoss(_Schema):
    seq: int
    t_ms: int
    quality_before: float
    quality_after: float
    drop: float
    sentence: str
    next_agent: AgentId | None
    next_agent_action: str | None


class ReportNarrative(_Schema):
    summary: str
    strengths: list[str]
    improvements: list[str]


class TextSpan(_Schema):
    start: int  # character offsets into ``text``
    end: int


class AnnotatedTurn(_Schema):
    seq: int
    speaker: Speaker
    text: str
    start_ms: int
    end_ms: int
    phase: Phase
    interrupted: bool
    color: AnswerColor | None = None  # candidate turns only
    quality: float | None = None
    filler_spans: list[TextSpan] = Field(default_factory=list)


class ReportResponse(_Schema):
    session_id: UUID
    status: JobStatus
    metrics: ReportMetrics | None = None
    radar: Radar | None = None
    moment_of_loss: MomentOfLoss | None = None
    narrative: ReportNarrative | None = None
    annotated_transcript: list[AnnotatedTurn] | None = None
    shared: bool = False
    history_incomplete: bool = False


class ThoughtEvent(_Schema):
    t_ms: int
    agent: ThoughtAgent
    kind: ThoughtKind
    trigger: str
    internal_reasoning: str
    target_claim: str | None = None
    metrics: dict[str, float] = Field(default_factory=dict)


class GhostResponse(_Schema):
    session_id: UUID
    transcript: list[AnnotatedTurn]
    thought_events: list[ThoughtEvent]
    moment_of_loss_t_ms: int | None


class ShareResponse(_Schema):
    url: str
    shared_at: datetime


class SharedReportResponse(_Schema):
    """Read-only public report: no PII beyond first name."""

    candidate_first_name: str | None
    mode: InterviewMode
    company_slug: str | None
    status: JobStatus
    metrics: ReportMetrics | None = None
    radar: Radar | None = None
    moment_of_loss: MomentOfLoss | None = None
    narrative: ReportNarrative | None = None
    annotated_transcript: list[AnnotatedTurn] | None = None
