"""Phase machine: timers, topic exhaustion, boundary-only transitions, forced closing."""

from mockos.modules.interview.domain.models import InterviewState
from mockos.modules.interview.domain.phases import (
    apply_transition,
    effective_phase_index,
    phase_ends_at_ms,
    phase_time_left_ms,
)
from mockos.shared.types import InterviewMode, Phase

MIN = 60_000


def _state(make_state) -> InterviewState:  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.FULL_PANEL)
    state.phase_turns = 3
    return state


def test_phase_ends_when_timer_expires(make_state) -> None:  # type: ignore[no-untyped-def]
    snap = _state(make_state).snapshot()
    assert phase_ends_at_ms(snap) == 2 * MIN
    assert effective_phase_index(snap, 2 * MIN - 1) == 0
    assert effective_phase_index(snap, 2 * MIN) == 1


def test_time_left_never_negative(make_state) -> None:  # type: ignore[no-untyped-def]
    snap = _state(make_state).snapshot()
    assert phase_time_left_ms(snap, 60_000) == 60_000
    assert phase_time_left_ms(snap, 10 * MIN) == 0


def test_topic_exhausted_ends_phase_early(make_state) -> None:  # type: ignore[no-untyped-def]
    state = _state(make_state)
    state.topic_exhausted = True
    assert effective_phase_index(state.snapshot(), 1) == 1


def test_last_phase_does_not_advance(make_state) -> None:  # type: ignore[no-untyped-def]
    state = _state(make_state)
    state.phase_index = len(state.plan.slots) - 1
    state.topic_exhausted = True
    assert effective_phase_index(state.snapshot(), 10 * MIN) == state.phase_index


def test_force_closing_jumps_to_closing(make_state) -> None:  # type: ignore[no-untyped-def]
    state = _state(make_state)
    state.force_closing = True
    closing = state.plan.slot_index(Phase.CLOSING)
    assert closing is not None
    assert effective_phase_index(state.snapshot(), 1) == closing


def test_force_closing_without_closing_slot_keeps_phase(make_state) -> None:  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.BLITZ)
    state.force_closing = True
    assert effective_phase_index(state.snapshot(), 1) == 0


def test_apply_transition_resets_phase_bookkeeping(make_state) -> None:  # type: ignore[no-untyped-def]
    state = _state(make_state)
    state.topic_exhausted = True
    new_phase = apply_transition(state, 1, now_ms=5_000)
    assert new_phase == Phase.DSA
    assert state.phase == Phase.DSA
    assert state.phase_started_at_ms == 5_000
    assert state.phase_turns == 0
    assert state.topic_exhausted is False


def test_apply_transition_same_index_is_noop(make_state) -> None:  # type: ignore[no-untyped-def]
    state = _state(make_state)
    assert apply_transition(state, 0, now_ms=1) is None
    assert state.phase_turns == 3


def test_apply_transition_rejects_out_of_range(make_state) -> None:  # type: ignore[no-untyped-def]
    import pytest

    state = _state(make_state)
    with pytest.raises(ValueError):
        apply_transition(state, 99, now_ms=0)
