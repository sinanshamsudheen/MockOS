"""Pure value types and tuning for the evaluation domain (stdlib + pydantic only)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mockos.shared.types import AnswerColor, Phase, ThoughtAgent

UNIT_MIN = 0.0
UNIT_MAX = 1.0


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class WordTiming(_Frozen):
    """One recognised word; times are session-relative milliseconds."""

    word: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    confidence: float = Field(ge=UNIT_MIN, le=UNIT_MAX)

    @model_validator(mode="after")
    def _end_not_before_start(self) -> WordTiming:
        if self.end_ms < self.start_ms:
            raise ValueError("end_ms must be >= start_ms")
        return self


_DEFAULT_FILLERS: tuple[str, ...] = (
    "um",
    "uh",
    "erm",
    "like",
    "you know",
    "basically",
    "actually",
    "matlab",
    "so",
    "yeah",
    "kind of",
    "sort of",
)
_DEFAULT_HEDGES: tuple[str, ...] = ("i think", "maybe", "probably", "i guess", "not sure")


class EvaluationTuning(_Frozen):
    """Every evaluation tunable that is not a ``Settings`` field.

    Settings-backed values (filler list, pace targets, pause minimum, quality threshold, ...)
    are passed in by bootstrap; the rest default here and are documented in the final report.
    """

    filler_phrases: tuple[str, ...] = _DEFAULT_FILLERS
    hedging_phrases: tuple[str, ...] = _DEFAULT_HEDGES
    pace_target_min_wpm: int = 120
    pace_target_max_wpm: int = 150
    pause_min_ms: int = 700
    hesitation_min_ms: int = 300
    pace_window_ms: int = 15_000
    next_action_max_chars: int = 160
    # acoustic confidence = 1 - (pause_w * p + hesitation_w * h + pace_w * v), penalties in [0, 1]
    acoustic_pause_weight: float = 0.4
    acoustic_hesitation_weight: float = 0.35
    acoustic_pace_weight: float = 0.25
    pauses_per_min_saturation: float = 6.0
    hesitations_per_min_saturation: float = 6.0
    pace_cv_saturation: float = 0.5
    # TurnEvaluation.confidence = language * w + acoustic * (1 - w)
    confidence_language_weight: float = 0.5
    # Phases in which the technical weight is redistributed to clarity/completeness.
    technical_shift_phases: tuple[Phase, ...] = (Phase.HR,)
    # Share of REPORT_DEADLINE_S the LLM call may use before the fallback narrative takes over.
    report_llm_budget_fraction: float = 0.8
    # Radar baseline used when a company profile has no value for an axis.
    default_radar_baseline: float = 0.5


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


class TurnScore(_Frozen):
    """Persisted evaluator result for one candidate turn (``app.turn_scores``)."""

    session_id: UUID
    seq: int
    quality: float = Field(ge=0, le=1)
    comfort: float = Field(ge=0, le=1)
    technical: float | None = Field(default=None, ge=0, le=1)
    clarity: float | None = Field(default=None, ge=0, le=1)
    completeness: float | None = Field(default=None, ge=0, le=1)
    acoustic_confidence: float | None = Field(default=None, ge=0, le=1)
    color: AnswerColor
    details: dict[str, object] = Field(default_factory=dict)


class ThoughtEntry(_Frozen):
    """Persisted thought event (``app.thought_events``)."""

    session_id: UUID
    t_ms: int = Field(ge=0)
    agent: ThoughtAgent
    kind: ThoughtKind
    trigger: str
    internal_reasoning: str = Field(max_length=300)
    target_claim: str | None = None
    metrics: dict[str, float] = Field(default_factory=dict)
