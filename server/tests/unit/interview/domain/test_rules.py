"""Stress interrupt rules (VOICE_PIPELINE.md §4, FR-VOICE-3, FR-VOICE-4)."""

from mockos.modules.interview.domain.phases import apply_transition
from mockos.modules.interview.domain.rules import (
    can_stress_interrupt,
    stress_still_warranted,
)
from mockos.shared.types import FocusTopic, InterviewMode, Phase

MIN = 60_000


def phase_index_of(state, phase):  # type: ignore[no-untyped-def]
    index = state.plan.slot_index(phase)
    assert index is not None, f"{phase} not in plan"
    return index


LONG = 80_000  # > STRESS_LONG_ANSWER_MS (75 s)
SHORT = 20_000


def _in_dsa(make_state, comfort):  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.FULL_PANEL, comfort=comfort)
    apply_transition(state, phase_index_of(state, Phase.DSA), now_ms=0)
    return state


def test_long_answer_with_consecutive_comfort_may_interrupt(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """FR-VOICE-3: long answer + comfort > 0.85 for 2 turns, not applied, mode allows."""
    snap = _in_dsa(make_state, (0.9, 0.9)).snapshot()
    assert can_stress_interrupt(
        snap, rules, now_ms=MIN, candidate_speaking_ms=LONG, barge_in_active=False
    )


def test_long_answer_with_low_comfort_may_not_interrupt(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """FR-VOICE-3: a long answer alone is not enough when comfort is low."""
    snap = _in_dsa(make_state, (0.2, 0.3)).snapshot()
    assert not can_stress_interrupt(
        snap, rules, now_ms=MIN, candidate_speaking_ms=LONG, barge_in_active=False
    )


def test_high_comfort_short_answer_may_not_interrupt(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    snap = _in_dsa(make_state, (0.9, 0.9)).snapshot()
    assert not can_stress_interrupt(
        snap, rules, now_ms=MIN, candidate_speaking_ms=SHORT, barge_in_active=False
    )


def test_barge_in_active_blocks_interrupt(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """FR-VOICE-4: candidate barge-in always wins."""
    snap = _in_dsa(make_state, (0.9, 0.9)).snapshot()
    assert not can_stress_interrupt(
        snap, rules, now_ms=MIN, candidate_speaking_ms=LONG, barge_in_active=True
    )


def test_already_applied_blocks_interrupt(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _in_dsa(make_state, (0.9, 0.9))
    state.stress_applied = True
    assert not can_stress_interrupt(
        state.snapshot(), rules, now_ms=MIN, candidate_speaking_ms=LONG, barge_in_active=False
    )


def test_coding_with_editor_focus_blocks_interrupt(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.FULL_PANEL, comfort=(0.9, 0.9))
    apply_transition(state, phase_index_of(state, Phase.CODING), now_ms=0)
    state.editor_focused = True
    assert not can_stress_interrupt(
        state.snapshot(), rules, now_ms=MIN, candidate_speaking_ms=LONG, barge_in_active=False
    )
    state.editor_focused = False
    assert can_stress_interrupt(
        state.snapshot(), rules, now_ms=MIN, candidate_speaking_ms=LONG, barge_in_active=False
    )


def test_focus_hr_never_interrupts(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.FOCUS, focus=FocusTopic.HR, comfort=(0.9, 0.9))
    assert not can_stress_interrupt(
        state.snapshot(), rules, now_ms=MIN, candidate_speaking_ms=LONG, barge_in_active=False
    )


def test_exact_threshold_is_not_enough_for_interrupt(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    snap = _in_dsa(make_state, (0.85, 0.85)).snapshot()
    assert not can_stress_interrupt(
        snap, rules, now_ms=MIN, candidate_speaking_ms=LONG, barge_in_active=False
    )


def test_deferred_stress_warranted_only_while_comfort_holds(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """Deferred stress: dropped when comfort fell below threshold."""
    holding = _in_dsa(make_state, (0.9,)).snapshot()
    fell = _in_dsa(make_state, (0.9, 0.2, 0.2)).snapshot()
    assert stress_still_warranted(holding, rules, now_ms=MIN)
    assert not stress_still_warranted(fell, rules, now_ms=MIN)


def test_deferred_stress_not_warranted_when_applied_or_disallowed(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _in_dsa(make_state, (0.9, 0.9))
    state.stress_applied = True
    assert not stress_still_warranted(state.snapshot(), rules, now_ms=MIN)
    focus = make_state(InterviewMode.FOCUS, focus=FocusTopic.HR, comfort=(0.9, 0.9))
    assert not stress_still_warranted(focus.snapshot(), rules, now_ms=MIN)
