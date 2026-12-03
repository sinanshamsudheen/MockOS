"""evaluation public facade: the ONLY thing other modules may import from evaluation."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import (
    AnswerColor,
    Branch,
    InterviewMode,
    JobStatus,
    Phase,
    SessionId,
    Speaker,
    ThoughtAgent,
    UserId,
)


class _Dto(BaseModel):
    model_config = ConfigDict(frozen=True)


class Word(_Dto):
    word: str
    start_ms: int
    end_ms: int
    confidence: float = Field(ge=0, le=1)


class ScoreTurnRequest(_Dto):
    session_id: SessionId
    seq: int
    mode: InterviewMode
    phase: Phase
    text: str
    question_text: str | None  # the agent turn being answered
    start_ms: int
    end_ms: int
    words: list[Word] = Field(default_factory=list)
    reference_notes: list[str] = Field(default_factory=list)
    previous_quality: float | None = None


class TurnEvaluation(_Dto):
    seq: int
    quality: float = Field(ge=0, le=1)
    comfort: float = Field(ge=0, le=1)
    technical_accuracy: float = Field(ge=0, le=1)
    clarity: float = Field(ge=0, le=1)
    completeness: float = Field(ge=0, le=1)
    acoustic_confidence: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)  # blended language + acoustic, for metrics.update
    color: AnswerColor
    claimed_complexity: str | None = None


ThoughtKindDto = Literal[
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


class ThoughtRecord(_Dto):
    session_id: SessionId
    t_ms: int
    agent: ThoughtAgent
    kind: ThoughtKindDto
    trigger: str
    internal_reasoning: str = Field(max_length=300)
    target_claim: str | None = None
    metrics: dict[str, float] = Field(default_factory=dict)


class ExplainTurnRequest(_Dto):
    """Async 'why did the agent ask that' explanation (pivot/probe thought events)."""

    session_id: SessionId
    t_ms: int
    agent: ThoughtAgent
    agent_text: str
    phase: Phase
    recent_transcript: str


class ReportTurn(_Dto):
    seq: int
    speaker: Speaker
    text: str
    start_ms: int
    end_ms: int
    phase: Phase
    interrupted: bool
    words: list[Word] = Field(default_factory=list)


class ReportRequest(_Dto):
    session_id: SessionId
    user_id: UserId
    mode: InterviewMode
    company_slug: str | None
    branch: Branch
    transcript: list[ReportTurn]
    code_summaries: list[str] = Field(default_factory=list)
    history_incomplete: bool = False


class EvaluationFacade(Protocol):
    async def score_turn(self, request: ScoreTurnRequest) -> TurnEvaluation:
        """Silent Evaluator (FR-EVAL-1): persists ``turn_scores``, emits a ``quality_drop``
        thought event when Δquality <= -QUALITY_DROP_THRESHOLD and publishes ``TurnScored``."""
        ...

    async def record_thought(self, record: ThoughtRecord) -> None: ...

    async def explain_turn(self, request: ExplainTurnRequest) -> None: ...

    async def start_report(self, request: ReportRequest) -> None:
        """Create the ``reports`` row (pending) and generate it in the background;
        publishes ``ReportReady``."""
        ...

    async def report_status(self, session_id: SessionId) -> JobStatus | None: ...

    def encode_words(self, words: list[Word], base_ms: int) -> bytes:
        """Compact word-timing codec (DATABASE.md §5); pure, cheap."""
        ...

    def decode_words(self, blob: bytes, text: str, base_ms: int) -> list[Word]: ...
