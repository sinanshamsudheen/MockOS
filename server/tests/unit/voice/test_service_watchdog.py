"""ServiceWatchdog (ARCHITECTURE §6): Cartesia first byte over the timeout -> one retry, then the
fallback; a reply that produces audio in time disarms the timer. Observed pushes come from a real
OpenAILLMService instance (constructed offline) so the source check is exercised for real."""

from __future__ import annotations

import asyncio
from typing import Any

from pipecat.frames.frames import (
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TTSAudioRawFrame,
)
from pipecat.observers.base_observer import FramePushed
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.openai.llm import OpenAILLMService

from mockos.modules.voice.providers.pipecat.degradation import ServiceWatchdog


class _Handler:
    def __init__(self) -> None:
        self.calls: list[tuple[int, str]] = []
        self.llm_ok = 0

    async def on_tts_timeout(self, attempt: int, text: str) -> str:
        self.calls.append((attempt, text))
        return "retry" if attempt == 1 else "fallback"

    async def on_llm_error(self, error: Any) -> None:
        return None

    def llm_succeeded(self) -> None:
        self.llm_ok += 1


def _push(source: Any, frame: Any) -> FramePushed:
    return FramePushed(
        source=source,
        destination=source,
        frame=frame,
        direction=FrameDirection.DOWNSTREAM,
        timestamp=0,
        first_push=True,
    )


async def test_first_byte_timeout_retries_once_then_falls_back() -> None:
    """FR-UI-7: no audio within the timeout -> retry; still none -> fallback (once each)."""
    llm = OpenAILLMService(api_key="sk-test")
    handler = _Handler()
    watchdog = ServiceWatchdog(first_byte_timeout_s=0.02, handler=handler)
    await watchdog.on_push_frame(_push(llm, LLMFullResponseStartFrame()))
    await watchdog.on_push_frame(_push(llm, LLMTextFrame("Walk me")))
    await watchdog.on_push_frame(_push(llm, LLMTextFrame(" through it.")))
    await asyncio.sleep(0.15)
    assert handler.calls == [(1, "Walk me through it."), (2, "Walk me through it.")]


async def test_audio_in_time_disarms_the_timer() -> None:
    llm = OpenAILLMService(api_key="sk-test")
    handler = _Handler()
    watchdog = ServiceWatchdog(first_byte_timeout_s=0.05, handler=handler)
    await watchdog.on_push_frame(_push(llm, LLMFullResponseStartFrame()))
    await watchdog.on_push_frame(_push(llm, LLMTextFrame("Hello")))
    await watchdog.on_push_frame(
        _push(object(), TTSAudioRawFrame(audio=b"\x00\x00", sample_rate=16000, num_channels=1))
    )
    await asyncio.sleep(0.12)
    assert handler.calls == []


async def test_successful_reply_is_reported_to_the_handler() -> None:
    llm = OpenAILLMService(api_key="sk-test")
    handler = _Handler()
    watchdog = ServiceWatchdog(first_byte_timeout_s=1.0, handler=handler)
    await watchdog.on_push_frame(_push(llm, LLMFullResponseEndFrame()))
    assert handler.llm_ok == 1
    await watchdog.on_push_frame(_push(object(), LLMFullResponseEndFrame()))
    assert handler.llm_ok == 1  # only the LLM's own end counts
