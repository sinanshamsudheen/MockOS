"""Silent Evaluator scoring math (AI_AGENTS.md §6.1). Pure.

``answer_quality = wt*technical + wc*clarity + wk*completeness`` with the weights from
``ScoringConfig``. In phases listed in ``EvaluationTuning.technical_shift_phases`` (HR by
default) the technical weight is redistributed to clarity and completeness in proportion to
their existing weights, so the weights still sum to 1.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator

from mockos.modules.evaluation.domain.models import (
    UNIT_MAX,
    UNIT_MIN,
    EvaluationTuning,
)
from mockos.shared.types import AnswerColor, Phase

WEIGHT_SUM_TOLERANCE = 1e-6


class ScoringConfig(BaseModel):
    """Weights and thresholds (Settings: WEIGHT_*, COLOR_*, QUALITY_DROP_THRESHOLD)."""

    model_config = ConfigDict(frozen=True)

    technical: float = 0.45
    clarity: float = 0.30
    completeness: float = 0.25
    comfort_quality: float = 0.6
    comfort_acoustic: float = 0.4
    color_green_min: float = 0.7
    color_yellow_min: float = 0.4
    quality_drop_threshold: float = 0.25

    @model_validator(mode="after")
    def _consistent(self) -> ScoringConfig:
        if abs(self.technical + self.clarity + self.completeness - 1.0) > WEIGHT_SUM_TOLERANCE:
            raise ValueError("quality weights must sum to 1")
        if abs(self.comfort_quality + self.comfort_acoustic - 1.0) > WEIGHT_SUM_TOLERANCE:
            raise ValueError("comfort weights must sum to 1")
        if self.color_yellow_min > self.color_green_min:
            raise ValueError("color_yellow_min must not exceed color_green_min")
        return self


def _clamp_unit(value: float) -> float:
    return min(UNIT_MAX, max(UNIT_MIN, value))


def phase_weights(
    phase: Phase, cfg: ScoringConfig, tuning: EvaluationTuning
) -> tuple[float, float, float]:
    """(technical, clarity, completeness) weights for ``phase``."""
    if phase not in tuning.technical_shift_phases:
        return cfg.technical, cfg.clarity, cfg.completeness
    base = cfg.clarity + cfg.completeness
    return (
        0.0,
        cfg.clarity + cfg.technical * cfg.clarity / base,
        cfg.completeness + cfg.technical * cfg.completeness / base,
    )


def answer_quality(
    technical: float,
    clarity: float,
    completeness: float,
    phase: Phase,
    cfg: ScoringConfig,
    tuning: EvaluationTuning,
) -> float:
    wt, wc, wk = phase_weights(phase, cfg, tuning)
    return _clamp_unit(wt * technical + wc * clarity + wk * completeness)


def comfort(quality: float, acoustic: float, cfg: ScoringConfig) -> float:
    return _clamp_unit(cfg.comfort_quality * quality + cfg.comfort_acoustic * acoustic)


def color_for(quality: float, cfg: ScoringConfig) -> AnswerColor:
    if quality >= cfg.color_green_min:
        return AnswerColor.GREEN
    if quality >= cfg.color_yellow_min:
        return AnswerColor.YELLOW
    return AnswerColor.RED


def blended_confidence(language: float, acoustic: float | None, tuning: EvaluationTuning) -> float:
    """Language and acoustic confidence blend; language alone when no timings exist."""
    if acoustic is None:
        return _clamp_unit(language)
    w = tuning.confidence_language_weight
    return _clamp_unit(w * language + (1.0 - w) * acoustic)


def is_quality_drop(previous: float | None, current: float, cfg: ScoringConfig) -> bool:
    """FR-GHOST-3: a drop is ``current - previous <= -QUALITY_DROP_THRESHOLD``."""
    if previous is None:
        return False
    delta = current - previous
    return delta <= -cfg.quality_drop_threshold
