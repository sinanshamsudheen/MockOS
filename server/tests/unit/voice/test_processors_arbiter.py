"""Frame-level tests: InterruptArbiter. FR-VOICE-2 (barge-in stops output same tick),
FR-VOICE-3 (stress gating), FR-VOICE-4 (candidate barge-in wins; stress deferred)."""

from __future__ import annotations

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    InterruptionFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
)
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame
from pipecat.tests.utils import run_test

from mockos.modules.voice.providers.pipecat.frames import StressInterruptRequestFrame
from mockos.modules.voice.providers.pipecat.processors.interrupt_arbiter import InterruptArbiter
from mockos.modules.voice.providers.pipecat.route_state import TurnRouteState
from mockos.shared.types import AgentId

from .processor_fakes import FakeClock, RecordingTurns, ids


def _arbiter(turns: RecordingTurns, state: TurnRouteState, clock: FakeClock) -> InterruptArbiter:
    return InterruptArbiter(turns=turns, session_id=ids()[0], clock=clock, route_state=state)


async def test_barge_in_interrupts_agent_speech_in_the_same_tick() -> None:
    """FR-VOICE-2: candidate StartOfTurn while the agent speaks pushes an InterruptionFrame
    right after it, marks barge-in, records it, and tells the client the agent is listening."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session)
    state = TurnRouteState(loaded_agent=AgentId.HR)
    clock = FakeClock()
    clock.t = 1200
    arbiter = InterruptArbiter(turns=turns, session_id=session, clock=clock, route_state=state)
    down, up = await run_test(
        arbiter,
        frames_to_send=[BotStartedSpeakingFrame(), ProposedUserStartedSpeakingFrame()],
    )
    names = [type(f) for f in down]
    start = names.index(ProposedUserStartedSpeakingFrame)
    assert names[start - 1] is InterruptionFrame
    assert state.barge_in is True
    assert turns.barge_ins == [1200]
    listening = [f.data for f in up if isinstance(f, RTVIServerMessageFrame)]
    assert listening[-1]["type"] == "agent.state"
    assert listening[-1]["speaking"] is False
    assert listening[-1]["agent"] == "hr"


async def test_start_of_turn_without_agent_speech_does_not_interrupt() -> None:
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session)
    state = TurnRouteState()
    down, _ = await run_test(
        _arbiter(turns, state, FakeClock()),
        frames_to_send=[ProposedUserStartedSpeakingFrame()],
    )
    assert InterruptionFrame not in [type(f) for f in down]
    assert turns.barge_ins == []
    assert state.barge_in is True


async def test_stress_request_during_barge_in_is_deferred_and_not_committed() -> None:
    """FR-VOICE-4: a stress request while the candidate barges in is buffered, not executed."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, can_stress=True, route_agent=AgentId.STRESS)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL, barge_in=True)
    down, _ = await run_test(
        _arbiter(turns, state, FakeClock()),
        frames_to_send=[StressInterruptRequestFrame(candidate_speaking_ms=90_000)],
    )
    assert turns.deferred == [0]
    assert state.deferred_stress is True
    assert state.pending_route is None
    assert all(type(f).__name__ != "StressCommitFrame" for f in down)


async def test_deferred_stress_runs_on_end_of_turn_only_if_still_warranted() -> None:
    """FR-VOICE-3/4: at EndOfTurn the deferred stress route is kept only if still warranted."""
    session, owner, _ = ids()
    for warranted, expect in ((True, True), (False, False)):
        turns = RecordingTurns(owner, session, route_agent=AgentId.STRESS, warranted=warranted)
        state = TurnRouteState(loaded_agent=AgentId.TECHNICAL, barge_in=True, deferred_stress=True)
        await run_test(
            _arbiter(turns, state, FakeClock()),
            frames_to_send=[ProposedUserStoppedSpeakingFrame()],
        )
        assert state.barge_in is False
        assert state.deferred_stress is False
        if expect:
            assert state.pending_route is not None
            assert state.pending_route.agent == AgentId.STRESS
            assert state.pending_route.is_stress_interrupt is True
        else:
            assert state.pending_route is None


async def test_stress_request_without_barge_in_executes_when_allowed() -> None:
    """FR-VOICE-3: when the turns rules allow it, the stress turn is committed now."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, can_stress=True, route_agent=AgentId.STRESS)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)
    down, _ = await run_test(
        _arbiter(turns, state, FakeClock()),
        frames_to_send=[StressInterruptRequestFrame(candidate_speaking_ms=90_000)],
    )
    assert "StressCommitFrame" in [type(f).__name__ for f in down]
    assert state.pending_route is not None
    assert state.pending_route.is_stress_interrupt


async def test_stress_request_refused_by_rules_is_ignored() -> None:
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, can_stress=False, route_agent=AgentId.STRESS)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)
    down, _ = await run_test(
        _arbiter(turns, state, FakeClock()),
        frames_to_send=[StressInterruptRequestFrame(candidate_speaking_ms=10)],
    )
    assert "StressCommitFrame" not in [type(f).__name__ for f in down]
    assert state.pending_route is None
