"""scoring.py: answer quality, comfort, colors, phase-aware weights, quality drops."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mockos.modules.evaluation.domain.models import EvaluationTuning
from mockos.modules.evaluation.domain.scoring import (
    ScoringConfig,
    answer_quality,
    blended_confidence,
    color_for,
    comfort,
    is_quality_drop,
    phase_weights,
)
from mockos.shared.types import AnswerColor, Phase

CFG = ScoringConfig()
TUNING = EvaluationTuning()


def test_default_quality_weights_match_spec() -> None:
    """AI_AGENTS.md §6.1: 0.45 technical, 0.30 clarity, 0.25 completeness."""
    assert (CFG.technical, CFG.clarity, CFG.completeness) == (0.45, 0.30, 0.25)


def test_answer_quality_formula_in_dsa_phase() -> None:
    """FR-EVAL-1: quality = 0.45*tech + 0.30*clarity + 0.25*completeness."""
    q = answer_quality(0.8, 0.6, 0.4, Phase.DSA, CFG, TUNING)
    assert q == pytest.approx(0.45 * 0.8 + 0.30 * 0.6 + 0.25 * 0.4)


def test_answer_quality_hand_checked_value() -> None:
    assert answer_quality(1.0, 0.5, 0.0, Phase.CODING, CFG, TUNING) == pytest.approx(0.6)


def test_hr_phase_shifts_technical_weight_to_clarity_and_completeness() -> None:
    """Phase-aware: in HR the technical term is replaced by clarity/completeness."""
    t, c, k = phase_weights(Phase.HR, CFG, TUNING)
    assert t == 0.0
    assert c + k == pytest.approx(1.0)
    # redistribution is proportional to the original clarity:completeness ratio
    assert c / k == pytest.approx(0.30 / 0.25)


def test_hr_phase_ignores_technical_score_entirely() -> None:
    low_tech = answer_quality(0.0, 1.0, 1.0, Phase.HR, CFG, TUNING)
    high_tech = answer_quality(1.0, 1.0, 1.0, Phase.HR, CFG, TUNING)
    assert low_tech == pytest.approx(1.0)
    assert high_tech == pytest.approx(1.0)


def test_non_hr_phase_keeps_original_weights() -> None:
    assert phase_weights(Phase.SYSTEM_DESIGN, CFG, TUNING) == (0.45, 0.30, 0.25)


def test_quality_is_clamped_to_unit_interval() -> None:
    assert answer_quality(1.0, 1.0, 1.0, Phase.DSA, CFG, TUNING) == pytest.approx(1.0)
    assert 0.0 <= answer_quality(0.0, 0.0, 0.0, Phase.DSA, CFG, TUNING) <= 1.0


def test_comfort_formula() -> None:
    """comfort = 0.6*quality + 0.4*acoustic."""
    assert comfort(0.5, 1.0, CFG) == pytest.approx(0.7)
    assert comfort(1.0, 0.0, CFG) == pytest.approx(0.6)


@pytest.mark.parametrize(
    ("quality", "expected"),
    [
        (0.70, AnswerColor.GREEN),  # boundary is inclusive
        (0.95, AnswerColor.GREEN),
        (0.69, AnswerColor.YELLOW),
        (0.40, AnswerColor.YELLOW),  # boundary is inclusive
        (0.39, AnswerColor.RED),
        (0.0, AnswerColor.RED),
    ],
)
def test_color_thresholds(quality: float, expected: AnswerColor) -> None:
    """FR-XRAY-1: green / yellow / red from COLOR_GREEN_MIN and COLOR_YELLOW_MIN."""
    assert color_for(quality, CFG) is expected


def test_color_thresholds_come_from_config() -> None:
    strict = ScoringConfig(color_green_min=0.9, color_yellow_min=0.5)
    assert color_for(0.8, strict) is AnswerColor.YELLOW
    assert color_for(0.8, CFG) is AnswerColor.GREEN


def test_blended_confidence_uses_acoustic_when_available() -> None:
    assert blended_confidence(0.8, 0.4, TUNING) == pytest.approx(0.6)


def test_blended_confidence_falls_back_to_language_without_timings() -> None:
    assert blended_confidence(0.8, None, TUNING) == pytest.approx(0.8)


def test_quality_drop_when_delta_at_threshold() -> None:
    """FR-GHOST-3: Δquality <= -QUALITY_DROP_THRESHOLD is a drop (boundary inclusive)."""
    assert is_quality_drop(0.8, 0.8 - CFG.quality_drop_threshold, CFG) is True


def test_no_drop_just_above_threshold() -> None:
    assert is_quality_drop(0.8, 0.8 - CFG.quality_drop_threshold + 0.001, CFG) is False


def test_no_drop_without_previous_quality() -> None:
    assert is_quality_drop(None, 0.0, CFG) is False


def test_rise_is_never_a_drop() -> None:
    assert is_quality_drop(0.2, 0.9, CFG) is False


@pytest.mark.parametrize(
    "kwargs",
    [
        {"technical": 0.5},  # quality weights no longer sum to 1
        {"comfort_quality": 0.5},  # comfort weights no longer sum to 1
        {"color_green_min": 0.3, "color_yellow_min": 0.4},  # yellow above green
    ],
)
def test_config_rejects_inconsistent_weights(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValidationError):
        ScoringConfig(**kwargs)
