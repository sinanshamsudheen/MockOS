"""Phase machine: when the current phase ends and which slot is current.

A phase ends when its timer expires or its owner signals ``topic_exhausted``. Transitions
are evaluated only at turn boundaries (the router and ``commit_route`` call this with the
boundary time), never mid-utterance. Closing is forced when a session budget is exhausted.
"""

from __future__ import annotations

from mockos.modules.interview.domain.models import InterviewState, InterviewStateSnapshot
from mockos.shared.types import Phase


def phase_ends_at_ms(snap: InterviewStateSnapshot) -> int:
    return snap.phase_started_at_ms + snap.plan.slots[snap.phase_index].duration_ms


def phase_time_left_ms(snap: InterviewStateSnapshot, now_ms: int) -> int:
    return max(0, phase_ends_at_ms(snap) - now_ms)


def effective_phase_index(snap: InterviewStateSnapshot, now_ms: int) -> int:
    """Index of the phase that should be current at a turn boundary happening at ``now_ms``."""
    last = len(snap.plan.slots) - 1
    if snap.force_closing:
        closing = snap.plan.slot_index(Phase.CLOSING)
        if closing is not None and closing > snap.phase_index:
            return closing
    if snap.phase_index >= last:
        return snap.phase_index
    expired = now_ms >= phase_ends_at_ms(snap)
    if expired or snap.topic_exhausted:
        return snap.phase_index + 1
    return snap.phase_index


def apply_transition(state: InterviewState, new_index: int, now_ms: int) -> Phase | None:
    """Move ``state`` to ``new_index`` at ``now_ms``. Returns the new phase, or ``None``."""
    if new_index == state.phase_index:
        return None
    if not 0 <= new_index < len(state.plan.slots):
        raise ValueError(f"phase index {new_index} out of range")
    state.phase_index = new_index
    state.phase_started_at_ms = now_ms
    state.phase_turns = 0
    state.topic_exhausted = False
    return state.phase
