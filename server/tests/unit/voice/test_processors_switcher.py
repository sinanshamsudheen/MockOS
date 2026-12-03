"""Frame-level tests: AgentSwitcher (commit once per turn; settings only on agent change).
FR-VOICE-5 (distinct voice per agent), FR-UI-3 (agent.state on commit), FR-VOICE-6 (silence)."""

from __future__ import annotations

from collections.abc import Sequence

from pipecat.frames.frames import (
    BotStoppedSpeakingFrame,
    LLMRunFrame,
    LLMUpdateSettingsFrame,
    ProposedUserStoppedSpeakingFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame
from pipecat.services.cartesia.tts import CartesiaTTSService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.tests.utils import run_test

from mockos.modules.voice.application.ports import RouteDecision
from mockos.modules.voice.providers.pipecat.frames import (
    RepeatLastFrame,
    SilenceElapsedFrame,
    StartIntroFrame,
    StressCommitFrame,
)
from mockos.modules.voice.providers.pipecat.processors.agent_switcher import AgentSwitcher
from mockos.modules.voice.providers.pipecat.route_state import TurnLatencyRecorder, TurnRouteState
from mockos.shared.types import AgentId, Phase, Pose

from .processor_fakes import SPEECH, FakeClock, RecordingTurns, ids


def _switcher(turns: RecordingTurns, state: TurnRouteState, session) -> AgentSwitcher:
    return AgentSwitcher(
        turns=turns,
        session_id=session,
        clock=FakeClock(),
        speech=SPEECH,
        route_state=state,
        recorder=TurnLatencyRecorder(),
    )


def _names(frames: Sequence[object]) -> list[str]:
    return [type(f).__name__ for f in frames]


async def test_end_of_turn_commits_once_and_pushes_prompt_and_voice_on_first_turn() -> None:
    """FR-VOICE-5: first committed turn loads the agent's system prompt and Cartesia voice."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, route_agent=AgentId.TECHNICAL)
    state = TurnRouteState()
    down, up = await run_test(
        _switcher(turns, state, session), frames_to_send=[ProposedUserStoppedSpeakingFrame()]
    )
    assert len(turns.commits) == 1
    llm = [f for f in down if isinstance(f, LLMUpdateSettingsFrame)]
    tts = [f for f in down if isinstance(f, TTSUpdateSettingsFrame)]
    assert len(llm) == 1
    assert isinstance(llm[0].delta, OpenAILLMService.Settings)
    assert llm[0].delta.system_instruction == "prompt:technical"
    assert len(tts) == 1
    assert isinstance(tts[0].delta, CartesiaTTSService.Settings)
    assert tts[0].delta.voice == "voice:technical"
    assert state.loaded_agent == AgentId.TECHNICAL
    speaking = [f.data for f in up if isinstance(f, RTVIServerMessageFrame)]
    assert speaking[-1] == {
        "type": "agent.state",
        "agent": "technical",
        "pose": "idle",
        "speaking": True,
        "ts_ms": 0,
    }
    assert "LLMRunFrame" not in _names(down)  # the aggregator runs the LLM on EndOfTurn


async def test_same_agent_next_turn_commits_without_reloading_settings() -> None:
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, route_agent=AgentId.TECHNICAL)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)
    down, _ = await run_test(
        _switcher(turns, state, session),
        frames_to_send=[ProposedUserStoppedSpeakingFrame(), ProposedUserStoppedSpeakingFrame()],
    )
    assert len(turns.commits) == 2
    assert not any(isinstance(f, (LLMUpdateSettingsFrame, TTSUpdateSettingsFrame)) for f in down)


async def test_agent_change_pushes_new_prompt_and_voice() -> None:
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, route_agent=AgentId.HR)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)
    down, _ = await run_test(
        _switcher(turns, state, session), frames_to_send=[ProposedUserStoppedSpeakingFrame()]
    )
    llm = [f for f in down if isinstance(f, LLMUpdateSettingsFrame)]
    assert isinstance(llm[0].delta, OpenAILLMService.Settings)
    assert llm[0].delta.system_instruction == "prompt:hr"
    assert state.loaded_agent == AgentId.HR


async def test_pending_eager_route_is_used_instead_of_deciding_again() -> None:
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, route_agent=AgentId.HR)
    pending = RouteDecision(
        agent=AgentId.TECHNICAL, reason="phase_owner", pose=Pose.THINKING, phase=Phase.DSA
    )
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL, pending_route=pending, speculating=True)
    await run_test(
        _switcher(turns, state, session), frames_to_send=[ProposedUserStoppedSpeakingFrame()]
    )
    assert turns.decide_calls == []
    assert turns.commits == [pending]
    assert state.pending_route is None
    assert state.speculating is False


async def test_intro_and_silence_turns_run_the_llm_after_settings() -> None:
    """FR-VOICE-1/6: client.ready starts the intro; a silence nudge starts an HR breather."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, route_agent=AgentId.HR)
    state = TurnRouteState()
    down, _ = await run_test(
        _switcher(turns, state, session),
        frames_to_send=[StartIntroFrame(), SilenceElapsedFrame(stage="nudge", silence_ms=8000)],
    )
    assert _names(down).count("LLMRunFrame") == 2
    silence_decides = [c for c in turns.decide_calls if c.silence_ms == 8000]
    assert len(silence_decides) == 1


async def test_stress_commit_runs_pending_stress_route() -> None:
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session, route_agent=AgentId.STRESS)
    stress = RouteDecision(
        agent=AgentId.STRESS,
        reason="stress_rule",
        pose=Pose.AGGRESSIVE,
        phase=Phase.DSA,
        is_stress_interrupt=True,
    )
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL, pending_route=stress)
    down, _ = await run_test(_switcher(turns, state, session), frames_to_send=[StressCommitFrame()])
    assert turns.commits == [stress]
    assert LLMRunFrame in [type(f) for f in down]
    assert state.deferred_stress is False


async def test_repeat_request_replays_last_agent_utterance() -> None:
    """FR-UI-7/NFR-A11Y: candidate.request_repeat speaks the last agent utterance again."""
    session, owner, _ = ids()
    turns = RecordingTurns(
        owner, session, last_utterance=(AgentId.HR, "Tell me about a time you led a team.")
    )
    state = TurnRouteState(loaded_agent=AgentId.HR)
    down, _ = await run_test(_switcher(turns, state, session), frames_to_send=[RepeatLastFrame()])
    speak = [f for f in down if isinstance(f, TTSSpeakFrame)]
    assert len(speak) == 1
    assert speak[0].text == "Tell me about a time you led a team."
    assert turns.commits == []


async def test_bot_stopped_reports_agent_not_speaking() -> None:
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session)
    state = TurnRouteState(loaded_agent=AgentId.HR)
    _, up = await run_test(
        _switcher(turns, state, session), frames_to_send=[BotStoppedSpeakingFrame()]
    )
    msgs = [f.data for f in up if isinstance(f, RTVIServerMessageFrame)]
    assert msgs[-1]["speaking"] is False
    assert msgs[-1]["agent"] == "hr"
