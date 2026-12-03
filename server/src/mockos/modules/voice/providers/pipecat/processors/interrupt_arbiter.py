"""Candidate barge-in always wins; agent-initiated (stress) interrupts are gated (FR-VOICE-2/3/4).

VOICE_PIPELINE.md §4. Decisions come from the turn router; this processor only sequences frames.
"""

from __future__ import annotations

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InterruptionFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from mockos.modules.voice.application.messages import agent_state
from mockos.modules.voice.application.ports import TurnRouter
from mockos.modules.voice.providers.pipecat.frames import (
    StressCommitFrame,
    StressInterruptRequestFrame,
)
from mockos.modules.voice.providers.pipecat.processors._client import send_to_client
from mockos.modules.voice.providers.pipecat.route_state import TurnRouteState
from mockos.shared.clock import SessionClock
from mockos.shared.types import AgentId, Pose, SessionId


class InterruptArbiter(FrameProcessor):
    def __init__(
        self,
        *,
        turns: TurnRouter,
        session_id: SessionId,
        clock: SessionClock,
        route_state: TurnRouteState,
    ) -> None:
        super().__init__()
        self._turns = turns
        self._session_id = session_id
        self._clock = clock
        self._state = route_state
        self._agent_speaking = False

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, BotStartedSpeakingFrame):
            self._agent_speaking = True
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._agent_speaking = False
        elif isinstance(frame, ProposedUserStartedSpeakingFrame):
            await self._on_candidate_start()
        elif isinstance(frame, StressInterruptRequestFrame):
            await self._on_stress_request(frame)
        elif isinstance(frame, ProposedUserStoppedSpeakingFrame):
            self._on_candidate_end()
        await self.push_frame(frame, direction)

    async def _on_candidate_start(self) -> None:
        self._state.barge_in = True
        if not self._agent_speaking:
            return
        now = self._clock.now_ms()
        self._turns.record_barge_in(self._session_id, now)
        await self.push_frame(InterruptionFrame())
        await send_to_client(
            self,
            agent_state(
                self._state.loaded_agent or AgentId.TECHNICAL, Pose.IDLE, speaking=False, ts_ms=now
            ),
        )

    async def _on_stress_request(self, frame: StressInterruptRequestFrame) -> None:
        now = self._clock.now_ms()
        if self._state.barge_in:
            self._turns.record_stress_deferred(self._session_id, now)
            self._state.deferred_stress = True
            return
        if not self._turns.can_stress_interrupt(self._session_id, frame.candidate_speaking_ms, now):
            return
        decision = self._turns.decide_route(self._session_id, now_ms=now, eager=False, silence_ms=0)
        if decision.agent != AgentId.STRESS:
            return
        self._state.pending_route = decision.model_copy(update={"is_stress_interrupt": True})
        self._state.deferred_stress = False
        if self._agent_speaking:
            await self.push_frame(InterruptionFrame())
        await self.push_frame(StressCommitFrame())

    def _on_candidate_end(self) -> None:
        self._state.barge_in = False
        if not self._state.deferred_stress:
            return
        self._state.deferred_stress = False
        if not self._turns.stress_still_warranted(self._session_id):
            return
        now = self._clock.now_ms()
        decision = self._turns.decide_route(self._session_id, now_ms=now, eager=False, silence_ms=0)
        if decision.agent == AgentId.STRESS:
            self._state.pending_route = decision.model_copy(update={"is_stress_interrupt": True})
