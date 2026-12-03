"""Live session registry: capacity and one-active-per-user, checked and mutated synchronously.

Admission is reserved before any ``await`` so two concurrent attaches cannot both pass the
capacity check (CODING_STANDARDS: audio-path state is owned by one task).
"""

from __future__ import annotations

import asyncio
from typing import Protocol

from mockos.modules.interview.application.errors import (
    CapacityFullError,
    SessionAlreadyActiveError,
)
from mockos.modules.interview.application.ports import TranscriptRow
from mockos.modules.interview.application.public import TurnLatency
from mockos.modules.interview.domain.budget import TurnBudget
from mockos.modules.interview.domain.models import InterviewState
from mockos.shared.types import AgentId, Branch, Difficulty, InterviewMode, SessionId, UserId


class Clock(Protocol):
    def now_ms(self) -> int: ...


class SessionRuntime:
    """Mutable state of one live session. Owned by the single event loop; never shared."""

    def __init__(
        self,
        *,
        session_id: SessionId,
        user_id: UserId,
        mode: InterviewMode,
        branch: Branch,
        state: InterviewState,
        clock: Clock,
        time_limit_ms: int,
        budget: TurnBudget,
        next_seq: int,
        company_name: str | None,
        company_difficulty: Difficulty | None,
    ) -> None:
        self.session_id = session_id
        self.user_id = user_id
        self.mode = mode
        self.branch = branch
        self.state = state
        self.clock = clock
        self.time_limit_ms = time_limit_ms
        self.budget = budget
        self.claimed_complexity: str | None = None  # latest evaluator complexity claim
        self.next_seq = next_seq
        self.company_name = company_name
        self.company_difficulty = company_difficulty
        self.segments: list[TranscriptRow] = []
        self.barge_in_active = False
        self.last_agent: tuple[AgentId, str] | None = None
        self.reference_notes: str | None = None
        self.quality_by_seq: dict[int, float] = {}
        self.latencies: list[TurnLatency] = []
        self.transport_connected = True
        self.limit_task: asyncio.Task[None] | None = None
        self.disconnect_task: asyncio.Task[None] | None = None


class SessionRegistry:
    def __init__(self, capacity: int, retry_after_s: int) -> None:
        self._capacity = capacity
        self._retry_after_s = retry_after_s
        self._live: dict[SessionId, SessionRuntime] = {}
        self._reserved: dict[SessionId, UserId] = {}

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def active_count(self) -> int:
        return len(self._live) + len(self._reserved)

    def get(self, session_id: SessionId) -> SessionRuntime | None:
        return self._live.get(session_id)

    def by_user(self, user_id: UserId) -> SessionRuntime | None:
        for runtime in self._live.values():
            if runtime.user_id == user_id:
                return runtime
        return None

    def check_admissible(self, user_id: UserId) -> None:
        if self.active_count >= self._capacity:
            raise CapacityFullError(
                "all interview rooms are busy", retry_after_s=self._retry_after_s
            )
        if self.by_user(user_id) is not None or user_id in self._reserved.values():
            raise SessionAlreadyActiveError()

    def reserve(self, session_id: SessionId, user_id: UserId) -> None:
        self.check_admissible(user_id)
        self._reserved[session_id] = user_id

    def cancel_reservation(self, session_id: SessionId) -> None:
        self._reserved.pop(session_id, None)

    def admit(self, runtime: SessionRuntime) -> None:
        if self._reserved.pop(runtime.session_id, None) is None:
            self.check_admissible(runtime.user_id)
        self._live[runtime.session_id] = runtime

    def release(self, session_id: SessionId) -> SessionRuntime | None:
        return self._live.pop(session_id, None)

    def runtimes(self) -> list[SessionRuntime]:
        return list(self._live.values())
