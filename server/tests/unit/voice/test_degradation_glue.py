"""Degradation glue with fake downstream (ARCHITECTURE.md §6, NFR-REL-1, FR-UI-7): LLM retry then
llm_unavailable with a thinking pose; TTS first-byte retry then tts.fallback + tts_fallback notice;
OpenAI error classification honours 429 Retry-After."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx2
import openai
from pipecat.frames.frames import InterruptionFrame, LLMRunFrame, TTSSpeakFrame

from mockos.modules.voice.providers.pipecat.degradation import (
    DegradationHandler,
    classify_llm_error,
)
from mockos.shared.types import AgentId


class FakeDown:
    def __init__(self) -> None:
        self.frames: list[Any] = []
        self.payloads: list[dict[str, Any]] = []

    async def queue(self, frame: Any) -> None:
        self.frames.append(frame)

    async def send(self, payload: Any) -> None:
        self.payloads.append(dict(payload))


def _handler(down: FakeDown) -> DegradationHandler:
    return DegradationHandler(
        downstream=down,
        loaded_agent=lambda: AgentId.HR,
        now_ms=lambda: 777,
        backoff_s=(0.2, 0.5, 1.2),
        retry_after_cap_s=60.0,
    )


def _status_error(status: int, headers: dict[str, str] | None = None) -> openai.APIStatusError:
    request = httpx2.Request("POST", "https://api.openai.test/v1/chat/completions")
    response = httpx2.Response(status, request=request, headers=headers or {})
    return openai.APIStatusError("boom", response=response, body=None)


def test_openai_errors_are_classified() -> None:
    """5xx and 429 are transient (429 honours Retry-After); other 4xx and unknown errors are not."""
    assert classify_llm_error(_status_error(503)) == (True, None)
    assert classify_llm_error(_status_error(429, {"retry-after": "2"})) == (True, 2.0)
    assert classify_llm_error(_status_error(400)) == (False, None)
    assert classify_llm_error(
        openai.APIConnectionError(request=httpx2.Request("POST", "http://x"))
    ) == (
        True,
        None,
    )
    assert classify_llm_error(None) == (False, None)


async def test_llm_failure_schedules_a_run_after_the_backoff() -> None:
    """ARCHITECTURE §6: retry with backoff 200 ms first; the retry queues an LLM run."""
    down = FakeDown()
    handler = _handler(down)
    await handler.on_llm_error(_fake_error(_status_error(503)))
    assert down.frames == []  # the retry is scheduled, not immediate
    await asyncio.sleep(0.35)
    assert any(isinstance(f, LLMRunFrame) for f in down.frames)


async def test_llm_gives_up_with_notice_and_thinking_pose() -> None:
    """ARCHITECTURE §6: after the schedule is spent -> llm_unavailable and a thinking pose."""
    down = FakeDown()
    handler = _handler(down)
    for _ in range(3):
        await handler.on_llm_error(_fake_error(_status_error(500)))
    await handler.on_llm_error(_fake_error(_status_error(500)))
    codes = [p.get("code") for p in down.payloads if p["type"] == "session.notice"]
    assert codes == ["llm_unavailable"]
    thinking = [p for p in down.payloads if p["type"] == "agent.state"]
    assert thinking
    assert thinking[-1]["pose"] == "thinking"
    assert thinking[-1]["agent"] == "hr"
    assert thinking[-1]["ts_ms"] == 777


async def test_non_retryable_llm_error_gives_up_immediately() -> None:
    down = FakeDown()
    await _handler(down).on_llm_error(_fake_error(_status_error(400)))
    assert [p.get("code") for p in down.payloads if p["type"] == "session.notice"] == [
        "llm_unavailable"
    ]


async def test_tts_timeout_retries_once_then_falls_back_with_the_text() -> None:
    """FR-UI-7: first byte timeout -> cancel and speak again; second -> tts.fallback + notice."""
    down = FakeDown()
    handler = _handler(down)
    assert await handler.on_tts_timeout(1, "Walk me through it.") == "retry"
    assert isinstance(down.frames[0], InterruptionFrame)
    assert isinstance(down.frames[1], TTSSpeakFrame)
    assert down.frames[1].text == "Walk me through it."

    assert await handler.on_tts_timeout(2, "Walk me through it.") == "fallback"
    fallback = [p for p in down.payloads if p["type"] == "tts.fallback"]
    assert fallback == [{"type": "tts.fallback", "agent": "hr", "text": "Walk me through it."}]
    notices = [p["code"] for p in down.payloads if p["type"] == "session.notice"]
    assert notices == ["tts_fallback"]


def _fake_error(exc: BaseException) -> Any:
    class _Err:
        exception = exc

    return _Err()
