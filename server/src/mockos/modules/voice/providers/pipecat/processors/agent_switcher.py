"""Commits the agent route once per candidate turn and swaps prompt and voice (FR-VOICE-5).

Settings are pushed only when the committed agent differs from the loaded one. The LLM is run
explicitly for intro, silence and stress turns; for EndOfTurn the user aggregator runs it.
"""

from __future__ import annotations

from pipecat.frames.frames import (
    BotStoppedSpeakingFrame,
    Frame,
    LLMRunFrame,
    LLMUpdateSettingsFrame,
    ProposedUserStoppedSpeakingFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.services.cartesia.tts import CartesiaTTSService
from pipecat.services.openai.llm import OpenAILLMService

from mockos.modules.voice.application.messages import agent_state
from mockos.modules.voice.application.ports import RouteDecision, SpeechConfig, TurnRouter
from mockos.modules.voice.providers.pipecat.frames import (
    RepeatLastFrame,
    SilenceElapsedFrame,
    StartIntroFrame,
    StressCommitFrame,
)
from mockos.modules.voice.providers.pipecat.processors._client import send_to_client
from mockos.modules.voice.providers.pipecat.route_state import TurnLatencyRecorder, TurnRouteState
from mockos.shared.clock import SessionClock
from mockos.shared.types import AgentId, Pose, SessionId


class AgentSwitcher(FrameProcessor):
    def __init__(
        self,
        *,
        turns: TurnRouter,
        session_id: SessionId,
        clock: SessionClock,
        speech: SpeechConfig,
        route_state: TurnRouteState,
        recorder: TurnLatencyRecorder,
    ) -> None:
        super().__init__()
        self._turns = turns
        self._session_id = session_id
        self._clock = clock
        self._speech = speech
        self._state = route_state
        self._recorder = recorder
        self._pose = Pose.IDLE

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        forward = True
        now = self._clock.now_ms()
        if isinstance(frame, ProposedUserStoppedSpeakingFrame):
            decision = self._state.pending_route or self._turns.decide_route(
                self._session_id, now_ms=now, eager=False, silence_ms=0
            )
            await self._commit(decision, now, run_llm=False)
        elif isinstance(frame, StressCommitFrame):
            forward = False
            decision = self._state.pending_route or self._turns.decide_route(
                self._session_id, now_ms=now, eager=False, silence_ms=0
            )
            self._state.deferred_stress = False
            await self._commit(decision, now, run_llm=True)
        elif isinstance(frame, StartIntroFrame):
            forward = False
            decision = self._turns.decide_route(
                self._session_id, now_ms=now, eager=False, silence_ms=0
            )
            await self._commit(decision, now, run_llm=True)
        elif isinstance(frame, SilenceElapsedFrame):
            forward = False
            decision = self._turns.decide_route(
                self._session_id, now_ms=now, eager=False, silence_ms=frame.silence_ms
            )
            await self._commit(decision, now, run_llm=True)
        elif isinstance(frame, RepeatLastFrame):
            forward = False
            utterance = self._turns.last_agent_utterance(self._session_id)
            if utterance is not None:
                await self.push_frame(TTSSpeakFrame(text=utterance[1]))
        elif isinstance(frame, BotStoppedSpeakingFrame):
            await send_to_client(
                self,
                agent_state(
                    self._state.loaded_agent or AgentId.TECHNICAL,
                    self._pose,
                    speaking=False,
                    ts_ms=now,
                ),
            )
        if forward:
            await self.push_frame(frame, direction)

    async def _commit(self, decision: RouteDecision, now: int, *, run_llm: bool) -> None:
        plan = self._turns.commit_route(self._session_id, decision, now)
        if plan.agent != self._state.loaded_agent:
            await self.push_frame(
                LLMUpdateSettingsFrame(
                    delta=OpenAILLMService.Settings(system_instruction=plan.system_prompt)
                )
            )
            await self.push_frame(
                TTSUpdateSettingsFrame(delta=CartesiaTTSService.Settings(voice=plan.voice_id))
            )
            self._state.loaded_agent = plan.agent
        self._state.pending_route = None
        self._state.speculating = False
        self._pose = plan.pose
        await send_to_client(self, agent_state(plan.agent, plan.pose, speaking=True, ts_ms=now))
        if run_llm:
            await self.push_frame(LLMRunFrame())
