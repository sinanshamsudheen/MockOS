"""Scoring arithmetic and colour consistency (FR-EVAL-1, AI_AGENTS §6.1)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mockos.modules.agents.domain.scoring import (
    ColorThresholds,
    ScoringRules,
    ScoringWeights,
    answer_quality,
    color_violation,
    expected_color,
)
from mockos.shared.types import AnswerColor

WEIGHTS = ScoringWeights(technical=0.45, clarity=0.30, completeness=0.25)
THRESHOLDS = ColorThresholds(green_min=0.7, yellow_min=0.4)
RULES = ScoringRules(weights=WEIGHTS, thresholds=THRESHOLDS)


def test_quality_uses_the_documented_weights() -> None:
    """FR-EVAL-1: quality = 0.45 tech + 0.30 clarity + 0.25 completeness."""
    assert answer_quality(1.0, 0.0, 0.0, WEIGHTS) == pytest.approx(0.45)
    assert answer_quality(0.0, 1.0, 0.0, WEIGHTS) == pytest.approx(0.30)
    assert answer_quality(0.0, 0.0, 1.0, WEIGHTS) == pytest.approx(0.25)
    assert answer_quality(0.8, 0.6, 0.4, WEIGHTS) == pytest.approx(0.36 + 0.18 + 0.10)


def test_quality_is_rounded_to_four_places() -> None:
    assert answer_quality(0.123456, 0.0, 0.0, WEIGHTS) == 0.0556
    assert answer_quality(0.1, 0.2, 0.3, WEIGHTS) == 0.18


@pytest.mark.parametrize(
    ("quality", "color"),
    [
        (0.7, AnswerColor.GREEN),  # exactly the green threshold is green
        (0.6999, AnswerColor.YELLOW),
        (0.4, AnswerColor.YELLOW),  # exactly the yellow threshold is yellow
        (0.3999, AnswerColor.RED),
        (0.0, AnswerColor.RED),
        (1.0, AnswerColor.GREEN),
    ],
)
def test_expected_color_boundaries(quality: float, color: AnswerColor) -> None:
    assert expected_color(quality, THRESHOLDS) is color


def test_color_violation_none_when_consistent() -> None:
    assert (
        color_violation(
            color=AnswerColor.GREEN,
            technical=0.9,
            clarity=0.8,
            completeness=0.8,
            rules=RULES,
        )
        is None
    )


def test_color_violation_message_states_expected_colour() -> None:
    """FR-EVAL-1: the retry message tells the model which colour the scores require."""
    message = color_violation(
        color=AnswerColor.GREEN,
        technical=0.1,
        clarity=0.1,
        completeness=0.1,
        rules=RULES,
    )
    assert message is not None
    assert "must be 'red'" in message
    assert "got 'green'" in message


def test_thresholds_come_from_rules_not_constants() -> None:
    """Weights and thresholds are injected, so a stricter rule set changes the verdict."""
    strict = ScoringRules(
        weights=WEIGHTS, thresholds=ColorThresholds(green_min=0.95, yellow_min=0.9)
    )
    assert (
        color_violation(
            color=AnswerColor.GREEN, technical=0.9, clarity=0.9, completeness=0.9, rules=strict
        )
        is not None
    )


def test_weights_must_sum_to_one() -> None:
    with pytest.raises(ValidationError, match=r"sum to 1\.0"):
        ScoringWeights(technical=0.5, clarity=0.5, completeness=0.5)


def test_thresholds_must_be_ordered() -> None:
    with pytest.raises(ValidationError, match="yellow_min"):
        ColorThresholds(green_min=0.3, yellow_min=0.5)


def test_scores_must_be_in_unit_range() -> None:
    with pytest.raises(ValidationError):
        ScoringWeights(technical=1.5, clarity=0.0, completeness=0.0)
