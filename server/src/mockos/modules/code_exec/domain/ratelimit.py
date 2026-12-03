"""Per-session run/submit spacing (FR-CODE-5, CODE_EXECUTION.md §3). Pure; clock injected."""

from __future__ import annotations

from uuid import UUID


class SessionRunLimiter:
    """At most one run/submit per ``min_interval_ms`` per session (process-local)."""

    def __init__(self, min_interval_ms: int) -> None:
        self._min_interval_ms = min_interval_ms
        self._last_ms: dict[UUID, int] = {}

    def try_acquire(self, session_id: UUID, now_ms: int) -> int | None:
        """Record an attempt. Returns ``None`` when allowed, else ms until the next allowed."""
        last = self._last_ms.get(session_id)
        if last is not None and now_ms - last < self._min_interval_ms:
            return self._min_interval_ms - (now_ms - last)
        self._last_ms[session_id] = now_ms
        return None
