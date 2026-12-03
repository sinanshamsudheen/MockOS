"""Speculative route at EagerEndOfTurn; confidence gate and single-route rule (NFR-LAT-1).

The route is decided once per eager prediction and only speculated when the routed agent's
prompt is already loaded (no speculation on agent switches). Pipecat's speculation gate holds
the response; this processor decides *whether* the eager frame may reach it and counts outcomes.
"""

from __future__ import annotations

from pipecat.frames.frames import (
    EagerTranscriptionFrame,
    Frame,
    ProposedUserStoppedSpeakingFrame,
    UserTurnResponseCancelFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from mockos.modules.voice.application.ports import SpeechConfig, TurnRouter
from mockos.modules.voice.providers.pipecat.route_state import TurnLatencyRecorder, TurnRouteState
from mockos.shared.clock import SessionClock
from mockos.shared.types import SessionId


def eot_confidence(result: object) -> float:
    if isinstance(result, dict):
        value = result.get("end_of_turn_confidence")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return 0.0


class SpeculativeTurnProcessor(FrameProcessor):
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

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        forward = True
        if isinstance(frame, EagerTranscriptionFrame):
            forward = self._on_eager(eot_confidence(frame.result))
        elif isinstance(frame, UserTurnResponseCancelFrame):
            self._on_cancel()
        elif isinstance(frame, ProposedUserStoppedSpeakingFrame):
            self._recorder.speculation_pending = self._state.speculating
            self._state.speculating = False
        if forward:
            await self.push_frame(frame, direction)

    def _on_eager(self, confidence: float) -> bool:
        self._state.speculating = False
        if confidence < self._speech.speculation_min_confidence:
            return False
        decision = self._turns.decide_route(
            self._session_id, now_ms=self._clock.now_ms(), eager=True, silence_ms=0
        )
        self._state.pending_route = decision
        if decision.agent != self._state.loaded_agent:
            return False
        self._state.speculating = True
        return True

    def _on_cancel(self) -> None:
        if self._state.speculating or self._recorder.speculation_pending:
            self._recorder.speculation_discarded += 1
            self._recorder.turn_hit = False
        self._state.speculating = False
        self._recorder.speculation_pending = False
