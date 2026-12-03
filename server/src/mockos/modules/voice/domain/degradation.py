"""Pure degradation decisions (ARCHITECTURE.md §6). Glue in ``providers/pipecat`` performs the
waiting and frame pushes; these functions only decide."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

TtsAction = Literal["retry", "fallback"]


def llm_retry_delay(
    attempt: int,
    *,
    retryable: bool,
    retry_after_s: float | None,
    backoff_s: Sequence[float],
    retry_after_cap_s: float,
) -> float | None:
    """Delay before retry number ``attempt`` (1-based count of failures so far), or ``None`` to
    give up and report ``llm_unavailable``. ``backoff_s`` is the schedule (LLM_RETRY_BACKOFF_S);
    ``retry_after_cap_s`` bounds a server-requested Retry-After so a hostile header cannot park
    the session."""
    if not retryable or not 1 <= attempt <= len(backoff_s):
        return None
    base = backoff_s[attempt - 1]
    if retry_after_s is None:
        return base
    return max(base, min(retry_after_s, retry_after_cap_s))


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
