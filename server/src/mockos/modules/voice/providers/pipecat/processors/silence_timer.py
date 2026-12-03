"""Silence escalation after an agent turn (FR-VOICE-6, VOICE_PIPELINE.md §9).

Starts when the agent stops speaking; candidate speech cancels it. Emits SilenceElapsedFrame
for the nudge and skip stages. Delays come from SpeechConfig unless overridden (tests).
"""

from __future__ import annotations

import asyncio

from pipecat.frames.frames import (
    BotStoppedSpeakingFrame,
    Frame,
    ProposedUserStartedSpeakingFrame,
    UserStartedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from mockos.modules.voice.application.ports import SpeechConfig
from mockos.modules.voice.providers.pipecat.frames import SilenceElapsedFrame
from mockos.shared.clock import SessionClock
from mockos.shared.tasks import fire_and_forget


class SilenceTimer(FrameProcessor):
    def __init__(
        self,
        *,
        speech: SpeechConfig,
        clock: SessionClock,
        nudge_after_ms: int | None = None,
        skip_after_ms: int | None = None,
    ) -> None:
        super().__init__()
        self._nudge_ms = speech.silence_nudge_ms if nudge_after_ms is None else nudge_after_ms
        self._skip_ms = speech.silence_skip_ms if skip_after_ms is None else skip_after_ms
        self._clock = clock
        self._task: asyncio.Task[None] | None = None
        self._since_ms = 0

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, BotStoppedSpeakingFrame):
            self._start()
        elif isinstance(frame, (ProposedUserStartedSpeakingFrame, UserStartedSpeakingFrame)):
            self._cancel()
        await self.push_frame(frame, direction)

    async def cleanup(self) -> None:
        self._cancel()
        await super().cleanup()

    def _start(self) -> None:
        self._cancel()
        self._since_ms = self._clock.now_ms()
        self._task = fire_and_forget(self._run(), name="voice-silence-timer")

    def _cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    async def _run(self) -> None:
        await asyncio.sleep(self._nudge_ms / 1000)
        await self.push_frame(
            SilenceElapsedFrame(stage="nudge", silence_ms=self._clock.now_ms() - self._since_ms)
        )
        await asyncio.sleep(max(0, self._skip_ms - self._nudge_ms) / 1000)
        await self.push_frame(
            SilenceElapsedFrame(stage="skip", silence_ms=self._clock.now_ms() - self._since_ms)
        )
