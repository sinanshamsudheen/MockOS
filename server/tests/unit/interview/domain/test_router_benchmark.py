"""NFR-LAT-3: router decision (snapshot + decide) stays under 5 ms with a long session."""

import statistics
import time

from mockos.modules.interview.domain.phases import apply_transition
from mockos.modules.interview.domain.router import RouterSignals, decide_next_speaker
from mockos.modules.interview.domain.rules import RulesConfig
from mockos.shared.types import InterviewMode, Phase


def phase_index_of(state, phase):  # type: ignore[no-untyped-def]
    index = state.plan.slot_index(phase)
    assert index is not None, f"{phase} not in plan"
    return index


def test_router_decision_median_under_5ms(make_state, rules: RulesConfig) -> None:  # type: ignore[no-untyped-def]
    """NFR-LAT-3: median over 2000 decisions with 60 completed turns of history."""
    comfort = tuple(0.3 + (i % 7) * 0.05 for i in range(60))
    state = make_state(InterviewMode.FULL_PANEL, comfort=comfort)
    apply_transition(state, phase_index_of(state, Phase.DSA), now_ms=0)
    state.phase_turns = 12
    signals = RouterSignals(now_ms=5_000, handoff_to=None, silence_ms=0)

    samples_ns: list[int] = []
    for _ in range(2000):
        start = time.perf_counter_ns()
        decide_next_speaker(state.snapshot(), signals, rules)
        samples_ns.append(time.perf_counter_ns() - start)

    median_ms = statistics.median(samples_ns) / 1_000_000
    assert median_ms < 5.0, f"router median {median_ms:.4f} ms"
