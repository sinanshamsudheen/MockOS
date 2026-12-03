"""Pure degradation decisions (ARCHITECTURE.md §6). Glue in ``providers/pipecat`` performs the
waiting and frame pushes; these functions only decide."""

from __future__ import annotations

from typing import Literal

#: Backoff between OpenAI retries after 5xx / timeout / 429 (seconds): 200, 500, 1200 ms.
LLM_BACKOFF_S: tuple[float, ...] = (0.2, 0.5, 1.2)
#: Upper bound on a server-requested Retry-After, so a hostile header cannot park the session.
RETRY_AFTER_CAP_S = 60.0

TtsAction = Literal["retry", "fallback"]


def llm_retry_delay(attempt: int, *, retryable: bool, retry_after_s: float | None) -> float | None:
    """Delay before retry number ``attempt`` (1-based count of failures so far), or ``None`` to
    give up and report ``llm_unavailable``."""
    if not retryable or not 1 <= attempt <= len(LLM_BACKOFF_S):
        return None
    base = LLM_BACKOFF_S[attempt - 1]
    if retry_after_s is None:
        return base
    return max(base, min(retry_after_s, RETRY_AFTER_CAP_S))


def parse_retry_after(value: str | None) -> float | None:
    """``Retry-After`` as delta-seconds. HTTP-date form and junk yield ``None``."""
    if value is None:
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    return seconds if seconds >= 0 else None


def tts_first_byte_action(timed_out_attempts: int) -> TtsAction:
    """After a first-byte timeout: retry once, then fall back to the client's system voice."""
    return "retry" if timed_out_attempts <= 1 else "fallback"
