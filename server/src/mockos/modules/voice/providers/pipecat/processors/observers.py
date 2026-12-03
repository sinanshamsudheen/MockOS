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
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    TTSTextFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed

from mockos.modules.voice.application.ports import (
    TranscriptSegment,
    TurnRouter,
    WordTime,
)
from mockos.modules.voice.domain.latency import TurnLatency
from mockos.modules.voice.providers.pipecat.processors.speculative_turn import eot_confidence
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
    ) -> None:
        super().__init__()
        self._clock = clock
        self._recorder = recorder
        self._route_state = route_state  # reserved: the latency marks do not depend on routing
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
        self._recorder.finish_turn(
            TurnLatency(
                turn_id=self._turn_id,
                eager_eot_ms=self._eager_ms,
                eot_ms=self._eot_ms,
                llm_first_token_ms=self._llm_ms,
                tts_first_byte_ms=self._tts_ms,
                audio_out_ms=now,
                speculation_hit=self._recorder.turn_hit,
            )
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
                words=_word_times(frame.result, start, now),
            ),
        )


def _word_times(result: object, default_start: int, default_end: int) -> tuple[WordTime, ...]:
    """Flux ``result["words"]``: times may be ``start_ms``/``end_ms`` ints or ``start``/``end``
    seconds; any missing time falls back to the turn bounds."""
    if not isinstance(result, dict):
        return ()
    raw = result.get("words")
    if not isinstance(raw, list):
        return ()
    words: list[WordTime] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        word = item.get("word")
        if not isinstance(word, str) or not word:
            continue
        words.append(
            WordTime(
                word=word,
                start_ms=_ms(item, "start_ms", "start", default_start),
                end_ms=_ms(item, "end_ms", "end", default_end),
                confidence=min(
                    1.0,
                    max(0.0, eot_confidence({"end_of_turn_confidence": item.get("confidence")})),
                ),
            )
        )
    return tuple(words)


def _ms(item: dict[object, object], ms_key: str, sec_key: str, default: int) -> int:
    ms = item.get(ms_key)
    if isinstance(ms, int) and not isinstance(ms, bool):
        return ms
    sec = item.get(sec_key)
    if isinstance(sec, (int, float)) and not isinstance(sec, bool):
        return round(float(sec) * 1000)
    return default
