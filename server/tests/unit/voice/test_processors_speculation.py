"""Frame-level tests: SpeculativeTurnProcessor and the speculation match policy.
NFR-LAT-1 (speculative route decided once at EagerEndOfTurn), FR-VOICE-1 (EagerEOT -> TurnResumed
cancels; EndOfTurn with the same text commits; different text restarts)."""

from __future__ import annotations

from pipecat.frames.frames import (
    EagerTranscriptionFrame,
    ProposedUserStoppedSpeakingFrame,
    UserTurnResponseCancelFrame,
)
from pipecat.tests.utils import SleepFrame, run_test

from mockos.modules.voice.providers.pipecat.processors.match_policy import SpeculationMatchPolicy
from mockos.modules.voice.providers.pipecat.processors.speculative_turn import (
    SpeculativeTurnProcessor,
)
from mockos.modules.voice.providers.pipecat.route_state import TurnLatencyRecorder, TurnRouteState
from mockos.shared.types import AgentId

from .processor_fakes import SPEECH, FakeClock, RecordingTurns, ids


def _eager(text: str, confidence: float) -> EagerTranscriptionFrame:
    return EagerTranscriptionFrame(
        text, "u", "2026-01-01T00:00:00Z", result={"end_of_turn_confidence": confidence}
    )


def _proc(
    turns: RecordingTurns, state: TurnRouteState, rec: TurnLatencyRecorder, session
) -> SpeculativeTurnProcessor:
    return SpeculativeTurnProcessor(
        turns=turns,
        session_id=session,
        clock=FakeClock(),
        speech=SPEECH,
        route_state=state,
        recorder=rec,
    )


async def test_confident_eager_eot_on_loaded_agent_is_forwarded_and_decided_once() -> None:
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, route_agent=AgentId.TECHNICAL)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)
    rec = TurnLatencyRecorder()
    down, _ = await run_test(
        _proc(turns, state, rec, session), frames_to_send=[_eager("i used a hashmap", 0.9)]
    )
    assert any(isinstance(f, EagerTranscriptionFrame) for f in down)
    assert len(turns.decide_calls) == 1
    assert turns.decide_calls[0].eager is True
    assert turns.commits == []  # commit_route is never called at eager time
    assert state.pending_route is not None
    assert state.pending_route.agent == AgentId.TECHNICAL
    assert state.speculating is True


async def test_low_confidence_eager_eot_is_dropped() -> None:
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)
    down, _ = await run_test(
        _proc(turns, state, TurnLatencyRecorder(), session),
        frames_to_send=[_eager("maybe", 0.5)],
    )
    assert not any(isinstance(f, EagerTranscriptionFrame) for f in down)
    assert turns.decide_calls == []
    assert state.speculating is False


async def test_eager_for_a_different_agent_is_not_speculated() -> None:
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, route_agent=AgentId.HR)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)
    down, _ = await run_test(
        _proc(turns, state, TurnLatencyRecorder(), session),
        frames_to_send=[_eager("hello", 0.95)],
    )
    assert not any(isinstance(f, EagerTranscriptionFrame) for f in down)
    assert state.speculating is False


async def test_turn_resumed_cancels_speculation_and_counts_discard() -> None:
    """TurnResumed: the speculative response is withdrawn; nothing is committed."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)
    rec = TurnLatencyRecorder()
    down, _ = await run_test(
        _proc(turns, state, rec, session),
        frames_to_send=[
            _eager("i used a hashmap", 0.9),
            SleepFrame(sleep=0.05),
            UserTurnResponseCancelFrame(),
        ],
    )
    assert state.speculating is False
    assert rec.speculation_discarded == 1
    assert rec.speculation_committed == 0
    assert any(isinstance(f, UserTurnResponseCancelFrame) for f in down)


async def test_end_of_turn_after_speculation_is_pending_until_audio() -> None:
    """Same text at EndOfTurn: the speculation stands and is confirmed (committed) when the
    first audio of the turn leaves (see TurnLatencyObserver)."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)
    rec = TurnLatencyRecorder()
    await run_test(
        _proc(turns, state, rec, session),
        frames_to_send=[_eager("i used a hashmap", 0.9), ProposedUserStoppedSpeakingFrame()],
    )
    assert rec.speculation_pending is True
    assert rec.speculation_discarded == 0


async def test_mismatch_restarts_as_a_discard() -> None:
    """Different text at EndOfTurn: Pipecat's match policy withdraws the speculation with a
    cancel that arrives at the turn end, which counts as a discard."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)
    rec = TurnLatencyRecorder()
    await run_test(
        _proc(turns, state, rec, session),
        frames_to_send=[
            _eager("i used a hashmap", 0.9),
            SleepFrame(sleep=0.05),
            ProposedUserStoppedSpeakingFrame(),
            SleepFrame(sleep=0.05),
            UserTurnResponseCancelFrame(),
        ],
    )
    assert rec.speculation_pending is False
    assert rec.speculation_discarded == 1


def test_match_policy_commit_rule() -> None:
    """VOICE_PIPELINE §3: equal text commits; filler append within max commits; content restarts."""
    policy = SpeculationMatchPolicy(fillers=SPEECH.fillers, max_filler_append=3)
    assert policy.matches("I used a hashmap.", "i used a hashmap") is True
    assert policy.matches("I used a hashmap", "I used a hashmap um yeah") is True
    assert policy.matches("I used a hashmap", "I used a hashmap and a trie") is False
