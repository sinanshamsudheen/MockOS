"""Degradation decisions (ARCHITECTURE.md §6): LLM backoff 200/500/1200 ms honouring Retry-After,
TTS first-byte retry once then fallback, Retry-After parsing. NFR-REL-1."""

from __future__ import annotations

import pytest

from mockos.modules.voice.domain.degradation import (
    llm_retry_delay,
    parse_retry_after,
    tts_first_byte_action,
)
from mockos.shared.config import Settings

SCHEDULE = (0.2, 0.5, 1.2)
CAP = 60.0


def test_llm_backoff_schedule_is_200_500_1200_ms() -> None:
    """NFR-REL-1: OpenAI 5xx/timeout backoff 200/500/1200 ms, then give up."""
    assert list(SCHEDULE) == Settings(APP_ENV="test", _env_file=None).LLM_RETRY_BACKOFF_S  # type: ignore[call-arg]
    assert [
        llm_retry_delay(
            a, retryable=True, retry_after_s=None, backoff_s=SCHEDULE, retry_after_cap_s=CAP
        )
        for a in (1, 2, 3)
    ] == [
        0.2,
        0.5,
        1.2,
    ]


def test_llm_gives_up_after_the_schedule_is_spent() -> None:
    assert (
        llm_retry_delay(
            4, retryable=True, retry_after_s=None, backoff_s=SCHEDULE, retry_after_cap_s=CAP
        )
        is None
    )


def test_non_retryable_errors_give_up_immediately() -> None:
    """4xx other than 429 (bad request, auth) are not transient."""
    assert (
        llm_retry_delay(
            1, retryable=False, retry_after_s=None, backoff_s=SCHEDULE, retry_after_cap_s=CAP
        )
        is None
    )


def test_retry_after_raises_the_delay_but_never_lowers_it() -> None:
    """429 honours Retry-After (ARCHITECTURE §6) and never retries sooner than the schedule."""
    assert (
        llm_retry_delay(
            1, retryable=True, retry_after_s=3.0, backoff_s=SCHEDULE, retry_after_cap_s=CAP
        )
        == 3.0
    )
    assert (
        llm_retry_delay(
            2, retryable=True, retry_after_s=0.1, backoff_s=SCHEDULE, retry_after_cap_s=CAP
        )
        == 0.5
    )


def test_retry_after_is_capped() -> None:
    """A hostile or huge Retry-After must not park the candidate for hours."""
    assert (
        llm_retry_delay(
            1, retryable=True, retry_after_s=10_000.0, backoff_s=SCHEDULE, retry_after_cap_s=CAP
        )
        == 60.0
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("2", 2.0), ("0", 0.0), ("1.5", 1.5), (None, None), ("", None), ("soon", None), ("-3", None)],
)
def test_parse_retry_after_seconds(raw: str | None, expected: float | None) -> None:
    assert parse_retry_after(raw) == expected


def test_tts_first_byte_retries_once_then_falls_back() -> None:
    """FR-UI-7 / ARCHITECTURE §6: Cartesia > timeout -> retry once, then tts.fallback."""
    assert tts_first_byte_action(1) == "retry"
    assert tts_first_byte_action(2) == "fallback"
    assert tts_first_byte_action(5) == "fallback"
