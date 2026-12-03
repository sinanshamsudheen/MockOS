"""Observers: per-turn latency marks (NFR-LAT-1/4) and transcript segments (FR-VOICE-7).

Observers see every push; ``data.first_push`` restricts handling to the first push of a frame.
Nothing here logs transcript text. Persistence goes through the synchronous interview facade
(which schedules its own background writes).
"""

from __future__ import annotations

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    EagerTranscriptionFrame,
    LLMTextFrame,
    MetricsFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    TTSTextFrame,
)
from pipecat.metrics.metrics import LLMUsageMetricsData, TTSUsageMetricsData
from pipecat.observers.base_observer import BaseObserver, FramePushed

from mockos.modules.voice.application.ports import (
    TranscriptSegment,
    TurnRecord,
    TurnRouter,
)
from mockos.modules.voice.domain.latency import TurnLatency
from mockos.modules.voice.providers.pipecat.flux_payload import word_times
from mockos.modules.voice.providers.pipecat.route_state import TurnLatencyRecorder, TurnRouteState
from mockos.shared.clock import SessionClock
from mockos.shared.types import SessionId, Speaker


class TurnLatencyObserver(BaseObserver):
    def __init__(
        self,
        *,
        clock: SessionClock,
        recorder: TurnLatencyRecorder,
        route_state: TurnRouteState,
        turns: TurnRouter | None = None,
        session_id: SessionId | None = None,
    ) -> None:
        super().__init__()
        self._clock = clock
        self._recorder = recorder
        self._route_state = route_state  # reserved: the latency marks do not depend on routing
        self._turns = turns
        self._session_id = session_id
        self._turn_id = 0
        self._eager_ms: int | None = None
        self._eot_ms: int | None = None
        self._llm_ms: int | None = None
        self._tts_ms: int | None = None
        self._active = False

    async def on_push_frame(self, data: FramePushed) -> None:
        if not data.first_push:
            return
        frame = data.frame
        now = self._clock.now_ms()
        if isinstance(frame, EagerTranscriptionFrame):
            self._eager_ms = now
        elif isinstance(frame, ProposedUserStoppedSpeakingFrame):
            self._turn_id += 1
            self._eot_ms = now
            self._llm_ms = None
            self._tts_ms = None
            self._active = True
        elif not self._active:
            return
        elif isinstance(frame, LLMTextFrame) and self._llm_ms is None:
            self._llm_ms = now
        elif isinstance(frame, (TTSStartedFrame, TTSTextFrame)) and self._tts_ms is None:
            self._tts_ms = now
        elif isinstance(frame, TTSAudioRawFrame):
            self._on_first_audio(now)

    def _on_first_audio(self, now: int) -> None:
        if self._recorder.speculation_pending:
            self._recorder.speculation_committed += 1
            self._recorder.speculation_pending = False
            self._recorder.turn_hit = True
        turn = TurnLatency(
            turn_id=self._turn_id,
            eager_eot_ms=self._eager_ms,
            eot_ms=self._eot_ms,
            llm_first_token_ms=self._llm_ms,
            tts_first_byte_ms=self._tts_ms,
            audio_out_ms=now,
            speculation_hit=self._recorder.turn_hit,
        )
        self._recorder.finish_turn(turn)
        if self._turns is not None and self._session_id is not None and turn.eot_ms is not None:
            # Numbers only: no transcript text leaves the pipeline (ARCHITECTURE.md §7).
            self._turns.record_turn_latency(
                self._session_id,
                TurnRecord(
                    eot_ms=turn.eot_ms,
                    first_audio_ms=turn.audio_out_ms,
                    eager_eot_ms=turn.eager_eot_ms,
                    speculation_hit=bool(turn.speculation_hit),
                ),
            )
        self._recorder.turn_hit = None
        self._active = False
        self._eager_ms = None


class TranscriptObserver(BaseObserver):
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
        self._turn_start_ms: int | None = None
        self._agent_start_ms: int | None = None
        self._agent_text: list[str] = []

    async def on_push_frame(self, data: FramePushed) -> None:
        if not data.first_push:
            return
        frame = data.frame
        now = self._clock.now_ms()
        if isinstance(frame, ProposedUserStartedSpeakingFrame):
            self._turn_start_ms = now
        elif isinstance(frame, BotStartedSpeakingFrame):
            self._agent_start_ms = now
            self._agent_text = []
        elif isinstance(frame, TTSTextFrame):
            self._agent_text.append(frame.text)
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._on_agent_done(now)
        elif isinstance(frame, TranscriptionFrame) and frame.finalized:
            self._on_candidate_final(frame, now)

    def _on_agent_done(self, now: int) -> None:
        text = " ".join(" ".join(self._agent_text).split())
        agent = self._state.loaded_agent
        if text and agent is not None:
            self._turns.append_transcript(
                self._session_id,
                TranscriptSegment(
                    speaker=Speaker(agent.value),
                    text=text,
                    start_ms=self._agent_start_ms if self._agent_start_ms is not None else now,
                    end_ms=now,
                    interrupted=self._state.barge_in,
                ),
            )
        self._agent_text = []
        self._agent_start_ms = None

    def _on_candidate_final(self, frame: TranscriptionFrame, now: int) -> None:
        text = frame.text.strip()
        if not text:
            return
        start = self._turn_start_ms if self._turn_start_ms is not None else now
        self._turn_start_ms = None
        self._turns.append_transcript(
            self._session_id,
            TranscriptSegment(
                speaker=Speaker.CANDIDATE,
                text=text,
                start_ms=start,
                end_ms=now,
                words=word_times(
                    frame.result, origin_ms=0, default_start_ms=start, default_end_ms=now
                ),
            ),
        )


class UsageObserver(BaseObserver):
    """Pipecat usage metrics -> budgets (NFR-COST-1): LLM total tokens and TTS characters."""

    def __init__(self, *, turns: TurnRouter, session_id: SessionId) -> None:
        super().__init__()
        self._turns = turns
        self._session_id = session_id

    async def on_push_frame(self, data: FramePushed) -> None:
        if not data.first_push or not isinstance(data.frame, MetricsFrame):
            return
        tokens = 0
        chars = 0
        for item in data.frame.data:
            if isinstance(item, LLMUsageMetricsData):
                tokens += item.value.total_tokens
            elif isinstance(item, TTSUsageMetricsData):
                chars += item.value
        if tokens or chars:
            self._turns.add_usage(self._session_id, tokens, chars)
