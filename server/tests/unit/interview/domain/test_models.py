"""Comfort EMA and the InterviewState snapshot (AI_AGENTS.md §5)."""

from uuid import uuid4

import pytest

from mockos.modules.interview.domain.models import CodeResultSummary, ema_last, ema_series
from mockos.shared.types import InterviewMode


def test_ema_series_alpha_half() -> None:
    """comfort_level is an EMA of comfort_history with alpha 0.5."""
    series = ema_series([0.2, 0.95, 0.95], 0.5)
    assert series == pytest.approx([0.2, 0.575, 0.7625])


def test_ema_last_empty_is_zero() -> None:
    assert ema_last([], 0.5) == 0.0


def test_comfort_level_is_last_ema(make_state) -> None:  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.FULL_PANEL, comfort=(0.2, 0.95, 0.95), alpha=0.5)
    assert state.comfort_level == pytest.approx(0.7625)
    assert state.snapshot().comfort_level == pytest.approx(0.7625)


def test_record_score_is_idempotent_per_seq(make_state) -> None:  # type: ignore[no-untyped-def]
    state = make_state()
    assert state.record_score(3, 0.8, 0.9) is True
    assert state.record_score(3, 0.8, 0.9) is False
    assert state.comfort_history == [0.9]
    assert state.quality_history == [0.8]
    assert state.scored_seqs == [3]


def test_snapshot_is_independent_of_later_mutation(make_state) -> None:  # type: ignore[no-untyped-def]
    state = make_state(comfort=(0.9,))
    snap = state.snapshot()
    state.record_score(1, 0.5, 0.1)
    assert snap.comfort_history == (0.9,)


def test_snapshot_reports_pending_code_result(make_state) -> None:  # type: ignore[no-untyped-def]
    state = make_state()
    assert state.snapshot().pending_code_result is False
    state.pending_code_result = CodeResultSummary(
        submission_id=uuid4(), summary_block="<code_result/>"
    )
    assert state.snapshot().pending_code_result is True


def test_state_round_trips_through_json(make_state) -> None:  # type: ignore[no-untyped-def]
    """Checkpoints are InterviewState.model_dump(mode='json') and must restore exactly."""
    from mockos.modules.interview.domain.models import InterviewState

    state = make_state(InterviewMode.BLITZ, comfort=(0.4, 0.9))
    state.stress_applied = True
    restored = InterviewState.model_validate(state.model_dump(mode="json"))
    assert restored == state
    assert restored.plan.agents == state.plan.agents
