"""Time helpers: session-relative milliseconds and wall-clock UTC."""

from __future__ import annotations

import time
from datetime import UTC, datetime


def utc_now() -> datetime:
    return datetime.now(UTC)


def monotonic_ms() -> int:
    return time.monotonic_ns() // 1_000_000


class SessionClock:
    """Milliseconds since the session started (monotonic). ``offset_ms`` supports resume."""

    def __init__(self, offset_ms: int = 0) -> None:
        self._start = monotonic_ms() - offset_ms

    def now_ms(self) -> int:
        return monotonic_ms() - self._start
