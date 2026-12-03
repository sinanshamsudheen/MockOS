"""Typed in-process async event bus and the cross-module domain events.

Events are defined here (shared kernel) because publishers and subscribers live in
different modules that may not import each other. Subscribers are registered only in
``bootstrap.py``. Handlers run as tracked fire-and-forget tasks so publishers never block
(important on the audio path).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable, Coroutine
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.shared.tasks import fire_and_forget
from mockos.shared.types import (
    EndReason,
    InterviewMode,
    JobStatus,
    Phase,
    SessionId,
    Speaker,
    SubmissionKind,
    SubmissionStatus,
    UserId,
)

logger = logging.getLogger(__name__)


class Event(BaseModel):
    model_config = ConfigDict(frozen=True)


class SessionStarted(Event):
    session_id: SessionId
    user_id: UserId
    mode: InterviewMode
    at: datetime


class PhaseChanged(Event):
    session_id: SessionId
    phase: Phase
    ends_at_ms: int
    ts_ms: int


class TurnCompleted(Event):
    session_id: SessionId
    seq: int
    speaker: Speaker
    start_ms: int
    end_ms: int
    interrupted: bool = False


class TurnScored(Event):
    session_id: SessionId
    seq: int
    quality: float
    comfort: float
    confidence: float
    clarity: float
    technical_accuracy: float
    ts_ms: int


class CodeProblemOpened(Event):
    session_id: SessionId
    problem_id: UUID
    ts_ms: int


class CodeEvaluated(Event):
    session_id: SessionId
    submission_id: UUID
    problem_id: UUID
    kind: SubmissionKind
    status: SubmissionStatus
    passed: int
    total: int
    failing: list[str]
    llm_summary: str  # the <code_result> block for the Technical Lead (CODE_EXECUTION.md §4)
    ts_ms: int


NoticeLevel = Literal["info", "warning", "error"]
NoticeCode = Literal[
    "stt_unavailable",
    "stt_reconnecting",
    "tts_fallback",
    "llm_unavailable",
    "db_degraded",
    "code_exec_slow",
    "reconnecting",
]


class NoticeRaised(Event):
    session_id: SessionId
    level: NoticeLevel
    code: NoticeCode
    message: str


class SessionEnding(Event):
    session_id: SessionId
    reason: EndReason
    in_ms: int


class SessionEnded(Event):
    session_id: SessionId
    user_id: UserId
    reason: EndReason
    at: datetime


class SessionInterrupted(Event):
    session_id: SessionId


class ReportReady(Event):
    session_id: SessionId
    status: JobStatus


class AccountDeleted(Event):
    user_id: UserId


type Handler[E: Event] = Callable[[E], Coroutine[Any, Any, None]]
type _AnyHandler = Callable[[Any], Coroutine[Any, Any, None]]


class EventBus:
    def __init__(self) -> None:
        self._handlers: defaultdict[type[Event], list[_AnyHandler]] = defaultdict(list)

    def subscribe[E: Event](self, event_type: type[E], handler: Handler[E]) -> None:
        self._handlers[event_type].append(handler)

    def handlers_for(self, event: Event) -> list[_AnyHandler]:
        return list(self._handlers.get(type(event), ()))

    def publish(self, event: Event) -> None:
        """Dispatch to every subscriber as a tracked background task. Never blocks."""
        for handler in self.handlers_for(event):
            fire_and_forget(handler(event), name=f"event:{type(event).__name__}")

    async def publish_and_wait(self, event: Event) -> None:
        """Await all handlers sequentially (tests, shutdown paths)."""
        for handler in self.handlers_for(event):
            try:
                await handler(event)
            except Exception:
                logger.exception("event handler failed for %s", type(event).__name__)
