"""Realtime (RTVI) message contract — the source of truth (API.md §3).

Server -> client messages are sent as RTVI server messages:
``{"label": "rtvi-ai", "type": "server-message", "data": <ServerMessage>}``.

Client -> server messages arrive as RTVI client messages:
``{"label": "rtvi-ai", "type": "client-message", "id": "...", "data": {"t": <type>, "d": {...}}}``;
the ``t`` value is the ``type`` discriminator below and ``d`` carries the remaining fields.

``scripts/export_contracts.py`` exports these to ``server/schemas/realtime.json``.
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from mockos.shared.types import AgentId, EndReason, Phase, Pose, SubmissionKind


class _Msg(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", json_schema_serialization_defaults_required=True
    )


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
CodeResultStatus = Literal["ok", "compile_error", "runtime_error", "timeout", "execution_failed"]


# --- server -> client ------------------------------------------------------------------


class AgentStateMessage(_Msg):
    type: Literal["agent.state"] = "agent.state"
    agent: AgentId
    pose: Pose
    speaking: bool
    ts_ms: int


class PhaseChangeMessage(_Msg):
    type: Literal["phase.change"] = "phase.change"
    phase: Phase
    ends_at_ms: int
    ts_ms: int


class MetricsUpdateMessage(_Msg):
    type: Literal["metrics.update"] = "metrics.update"
    confidence: float = Field(ge=0, le=1)
    clarity: float = Field(ge=0, le=1)
    technical_accuracy: float = Field(ge=0, le=1)
    ts_ms: int


class CodeOpenMessage(_Msg):
    type: Literal["code.open"] = "code.open"
    problem_id: UUID
    ts_ms: int


class CodeResultMessage(_Msg):
    type: Literal["code.result"] = "code.result"
    submission_id: UUID
    kind: SubmissionKind
    passed: int
    total: int
    failing: list[str]
    status: CodeResultStatus
    ts_ms: int


class SessionNoticeMessage(_Msg):
    type: Literal["session.notice"] = "session.notice"
    level: NoticeLevel
    code: NoticeCode
    message: str


class TtsFallbackMessage(_Msg):
    type: Literal["tts.fallback"] = "tts.fallback"
    agent: AgentId
    text: str


class SessionEndingMessage(_Msg):
    type: Literal["session.ending"] = "session.ending"
    reason: EndReason
    in_ms: int


ServerMessage = Annotated[
    AgentStateMessage
    | PhaseChangeMessage
    | MetricsUpdateMessage
    | CodeOpenMessage
    | CodeResultMessage
    | SessionNoticeMessage
    | TtsFallbackMessage
    | SessionEndingMessage,
    Field(discriminator="type"),
]


# --- client -> server ------------------------------------------------------------------


class ClientReadyMessage(_Msg):
    """Scene + audio ready; server starts the intro."""

    type: Literal["client.ready"] = "client.ready"


class EditorFocusMessage(_Msg):
    """Suppresses stress interrupts while typing."""

    type: Literal["editor.focus"] = "editor.focus"
    focused: bool


class RequestRepeatMessage(_Msg):
    type: Literal["candidate.request_repeat"] = "candidate.request_repeat"


class EndSessionMessage(_Msg):
    type: Literal["candidate.end_session"] = "candidate.end_session"


ClientMessage = Annotated[
    ClientReadyMessage | EditorFocusMessage | RequestRepeatMessage | EndSessionMessage,
    Field(discriminator="type"),
]

server_message_adapter: TypeAdapter[ServerMessage] = TypeAdapter(ServerMessage)
client_message_adapter: TypeAdapter[ClientMessage] = TypeAdapter(ClientMessage)
