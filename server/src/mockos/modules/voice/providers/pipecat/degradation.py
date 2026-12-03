"""Degradation glue (ARCHITECTURE.md §6). Decisions live in ``domain/degradation.py``; this module
only observes frames, waits, and pushes the resulting frames and client messages."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from typing import Protocol

import openai
from pipecat.frames.frames import (
    ErrorFrame,
    Frame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMRunFrame,
    LLMTextFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.services.openai.llm import OpenAILLMService

from mockos.modules.voice.application.messages import (
    ServerPayload,
    agent_state,
    notice_payload,
    tts_fallback,
)
from mockos.modules.voice.domain.degradation import (
    llm_retry_delay,
    parse_retry_after,
    tts_first_byte_action,
)
from mockos.shared.tasks import fire_and_forget
from mockos.shared.types import AgentId, Pose


def classify_llm_error(exc: BaseException | None) -> tuple[bool, float | None]:
    """(retryable, Retry-After seconds). 429 and 5xx and connection/timeout errors are transient."""
    if isinstance(exc, openai.APIStatusError):
        retryable = exc.status_code == 429 or exc.status_code >= 500
        retry_after = (
            parse_retry_after(exc.response.headers.get("retry-after")) if exc.response else None
        )
        return retryable, retry_after
    if isinstance(exc, openai.APIConnectionError):  # includes APITimeoutError
        return True, None
    return False, None


def _is_llm(data: FramePushed) -> bool:
    return isinstance(data.source, OpenAILLMService)


class Downstream(Protocol):
    """What the recovery handler may do to the running pipeline."""

    async def queue(self, frame: Frame) -> None: ...

    async def send(self, payload: ServerPayload) -> None: ...


class DegradationHandler:
    def __init__(
        self,
        *,
        downstream: Downstream,
        loaded_agent: Callable[[], AgentId | None],
        now_ms: Callable[[], int],
        backoff_s: Sequence[float],
        retry_after_cap_s: float,
    ) -> None:
        self._down = downstream
        self._agent = loaded_agent
        self._backoff_s = tuple(backoff_s)
        self._retry_after_cap_s = retry_after_cap_s
        self._now_ms = now_ms
        self._llm_failures = 0

    def llm_succeeded(self) -> None:
        self._llm_failures = 0

    async def on_llm_error(self, error: ErrorFrame) -> None:
        retryable, retry_after = classify_llm_error(error.exception)
        self._llm_failures += 1
        delay = llm_retry_delay(
            self._llm_failures,
            retryable=retryable,
            retry_after_s=retry_after,
            backoff_s=self._backoff_s,
            retry_after_cap_s=self._retry_after_cap_s,
        )
        if delay is None:
            self._llm_failures = 0
            await self._down.send(
                notice_payload(
                    "error", "llm_unavailable", "The interviewer is unavailable right now."
                )
            )
            await self._down.send(
                agent_state(
                    self._agent() or AgentId.TECHNICAL,
                    Pose.THINKING,
                    speaking=False,
                    ts_ms=self._now_ms(),
                )
            )
            return
        fire_and_forget(self._retry_llm_after(delay), name="voice-llm-retry")

    async def _retry_llm_after(self, delay: float) -> None:
        await asyncio.sleep(delay)
        await self._down.queue(LLMRunFrame())

    async def on_tts_timeout(self, attempt: int, text: str) -> str:
        """Returns the action taken: ``retry`` (speak the text again) or ``fallback``."""
        if tts_first_byte_action(attempt) == "retry":
            await self._down.queue(InterruptionFrame())
            await self._down.queue(TTSSpeakFrame(text))
            return "retry"
        await self._down.queue(InterruptionFrame())
        agent = self._agent() or AgentId.TECHNICAL
        await self._down.send(tts_fallback(agent, text))
        await self._down.send(
            notice_payload("warning", "tts_fallback", "Using system voice; reduced quality.")
        )
        return "fallback"


class WatchdogSink(Protocol):
    """What the watchdog needs from the recovery handler."""

    async def on_tts_timeout(self, attempt: int, text: str) -> str: ...

    async def on_llm_error(self, error: ErrorFrame) -> None: ...

    def llm_succeeded(self) -> None: ...


class ServiceWatchdog(BaseObserver):
    """Arms a first-byte timer when a reply starts, disarms on the first TTS audio frame, and
    routes LLM errors to the handler. Observes every push; acts only on first pushes."""

    def __init__(
        self,
        *,
        first_byte_timeout_s: float,
        handler: WatchdogSink,
    ) -> None:
        super().__init__()
        self._timeout = first_byte_timeout_s
        self._handler = handler
        self._text = ""
        self._timer: asyncio.Task[None] | None = None
        self._timeouts = 0
        self._armed_for_reply = False

    async def on_push_frame(self, data: FramePushed) -> None:
        if not data.first_push:
            return
        frame = data.frame
        if isinstance(frame, ErrorFrame) and _is_llm(data):
            await self._handler.on_llm_error(frame)
        elif isinstance(frame, LLMFullResponseStartFrame) and isinstance(
            data.source, OpenAILLMService
        ):
            self._text = ""
            self._timeouts = 0
            self._armed_for_reply = False
        elif isinstance(frame, LLMTextFrame) and _is_llm(data):
            if not self._armed_for_reply:
                self._armed_for_reply = True
                self._arm()
            self._text += frame.text
        elif isinstance(frame, TTSAudioRawFrame):
            self._disarm()
        elif isinstance(frame, LLMFullResponseEndFrame) and isinstance(
            data.source, OpenAILLMService
        ):
            self._handler.llm_succeeded()

    def _arm(self) -> None:
        self._timer = fire_and_forget(self._watch(), name="voice-tts-watchdog")

    def _disarm(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    async def _watch(self) -> None:
        await asyncio.sleep(self._timeout)
        self._timeouts += 1
        self._timer = None
        action = await self._handler.on_tts_timeout(self._timeouts, self._text)
        if action == "retry":
            self._arm()
