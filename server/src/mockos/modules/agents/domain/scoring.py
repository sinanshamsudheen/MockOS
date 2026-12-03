"""Turn-score arithmetic and output-consistency rules (AI_AGENTS.md §6.1, FR-EVAL-1).

Weights and thresholds are values passed in by the caller (built from Settings); nothing
here hardcodes them.
"""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mockos.shared.types import AnswerColor

_WEIGHT_SUM_TOLERANCE = 1e-6


class ScoringWeights(BaseModel):
    model_config = ConfigDict(frozen=True)

    technical: float = Field(ge=0, le=1)
    clarity: float = Field(ge=0, le=1)
    completeness: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _sum_to_one(self) -> Self:
        total = self.technical + self.clarity + self.completeness
        if abs(total - 1.0) > _WEIGHT_SUM_TOLERANCE:
            raise ValueError(f"scoring weights must sum to 1.0, got {total}")
        return self


class ColorThresholds(BaseModel):
    model_config = ConfigDict(frozen=True)

    green_min: float = Field(ge=0, le=1)
    yellow_min: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.yellow_min > self.green_min:
            raise ValueError("yellow_min must not exceed green_min")
        return self


class ScoringRules(BaseModel):
    model_config = ConfigDict(frozen=True)

    weights: ScoringWeights
    thresholds: ColorThresholds


def answer_quality(
    technical: float, clarity: float, completeness: float, weights: ScoringWeights
) -> float:
    """Composite quality, rounded to 4 dp so threshold comparisons are stable."""
    raw = (
        weights.technical * technical
        + weights.clarity * clarity
        + weights.completeness * completeness
    )
    return round(raw, 4)


def expected_color(quality: float, thresholds: ColorThresholds) -> AnswerColor:
    if quality >= thresholds.green_min:
        return AnswerColor.GREEN
    if quality >= thresholds.yellow_min:
        return AnswerColor.YELLOW
    return AnswerColor.RED


def color_violation(
    *,
    color: AnswerColor,
    technical: float,
    clarity: float,
    completeness: float,
    rules: ScoringRules,
) -> str | None:
    """Return a retry message when ``color`` disagrees with the computed quality, else None."""
    quality = answer_quality(technical, clarity, completeness, rules.weights)
    expected = expected_color(quality, rules.thresholds)
    if color == expected:
        return None
    return (
        f"color must be '{expected.value}' because answer_quality is {quality:.4f} "
        f"(green >= {rules.thresholds.green_min}, yellow >= {rules.thresholds.yellow_min}); "
        f"got '{color.value}'. Recompute the color from the scores."
    )
