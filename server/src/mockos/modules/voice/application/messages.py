"""Shared events and domain values -> RTVI server message payloads (API.md §3).

Payloads are plain dicts shaped like ``api/realtime_schemas.py`` (the source of truth). The
api layer may not be imported from here, so ``tests/unit/voice`` validates every payload
through the contract adapters.
"""

from __future__ import annotations

from typing import Literal, TypedDict

from mockos.shared.events import (
    CodeEvaluated,
    CodeProblemOpened,
    NoticeRaised,
    PhaseChanged,
    SessionEnding,
    TurnScored,
)
from mockos.shared.types import AgentId, Phase, Pose


class AgentStatePayload(TypedDict):
    type: Literal["agent.state"]
    agent: str
    pose: str
    speaking: bool
    ts_ms: int


class PhaseChangePayload(TypedDict):
    type: Literal["phase.change"]
    phase: str
    ends_at_ms: int
    ts_ms: int


class MetricsUpdatePayload(TypedDict):
    type: Literal["metrics.update"]
    confidence: float
    clarity: float
    technical_accuracy: float
    ts_ms: int


class CodeOpenPayload(TypedDict):
    type: Literal["code.open"]
    problem_id: str
    ts_ms: int


class CodeResultPayload(TypedDict):
    type: Literal["code.result"]
    submission_id: str
    kind: str
    passed: int
    total: int
    failing: list[str]
    status: str
    ts_ms: int


class SessionNoticePayload(TypedDict):
    type: Literal["session.notice"]
    level: str
    code: str
    message: str


class TtsFallbackPayload(TypedDict):
    type: Literal["tts.fallback"]
    agent: str
    text: str


class SessionEndingPayload(TypedDict):
    type: Literal["session.ending"]
    reason: str
    in_ms: int


type ServerPayload = (
    AgentStatePayload
    | PhaseChangePayload
    | MetricsUpdatePayload
    | CodeOpenPayload
    | CodeResultPayload
    | SessionNoticePayload
    | TtsFallbackPayload
    | SessionEndingPayload
)


def agent_state(agent: AgentId, pose: Pose, *, speaking: bool, ts_ms: int) -> AgentStatePayload:
    return {
        "type": "agent.state",
        "agent": str(agent),
        "pose": str(pose),
        "speaking": speaking,
        "ts_ms": ts_ms,
    }


def phase_change(event: PhaseChanged) -> PhaseChangePayload:
    return {
        "type": "phase.change",
        "phase": str(Phase(event.phase)),
        "ends_at_ms": event.ends_at_ms,
        "ts_ms": event.ts_ms,
    }


def metrics_update(event: TurnScored) -> MetricsUpdatePayload:
    return {
        "type": "metrics.update",
        "confidence": event.confidence,
        "clarity": event.clarity,
        "technical_accuracy": event.technical_accuracy,
        "ts_ms": event.ts_ms,
    }


def code_open(event: CodeProblemOpened) -> CodeOpenPayload:
    return {"type": "code.open", "problem_id": str(event.problem_id), "ts_ms": event.ts_ms}


def code_result(event: CodeEvaluated) -> CodeResultPayload:
    return {
        "type": "code.result",
        "submission_id": str(event.submission_id),
        "kind": str(event.kind),
        "passed": event.passed,
        "total": event.total,
        "failing": list(event.failing),
        "status": str(event.status),
        "ts_ms": event.ts_ms,
    }


def session_notice(event: NoticeRaised) -> SessionNoticePayload:
    return {
        "type": "session.notice",
        "level": event.level,
        "code": event.code,
        "message": event.message,
    }


def notice_payload(level: str, code: str, message: str) -> SessionNoticePayload:
    return {"type": "session.notice", "level": level, "code": code, "message": message}


def session_ending(event: SessionEnding) -> SessionEndingPayload:
    return {"type": "session.ending", "reason": str(event.reason), "in_ms": event.in_ms}


def tts_fallback(agent: AgentId, text: str) -> TtsFallbackPayload:
    return {"type": "tts.fallback", "agent": str(agent), "text": text}
