"""Realtime payloads (application/messages.py) validate against the committed contract models
(api/realtime_schemas.py), and client messages round-trip (API.md §3, §4.1)."""

from __future__ import annotations

from uuid import uuid4

from mockos.modules.voice.api.realtime_schemas import (
    client_message_adapter,
    server_message_adapter,
)
from mockos.modules.voice.application import messages as m
from mockos.shared.events import (
    CodeEvaluated,
    CodeProblemOpened,
    NoticeRaised,
    PhaseChanged,
    SessionEnding,
    TurnScored,
)
from mockos.shared.types import (
    AgentId,
    EndReason,
    Phase,
    Pose,
    SubmissionKind,
    SubmissionStatus,
    new_id,
)


def test_every_server_payload_validates_against_the_contract() -> None:
    sid = new_id()
    payloads: list[object] = [
        m.agent_state(AgentId.STRESS, Pose.AGGRESSIVE, speaking=True, ts_ms=10),
        m.phase_change(PhaseChanged(session_id=sid, phase=Phase.CODING, ends_at_ms=900, ts_ms=1)),
        m.metrics_update(
            TurnScored(
                session_id=sid,
                seq=1,
                quality=0.5,
                comfort=0.5,
                confidence=0.1,
                clarity=0.2,
                technical_accuracy=0.3,
                ts_ms=2,
            )
        ),
        m.code_open(CodeProblemOpened(session_id=sid, problem_id=uuid4(), ts_ms=3)),
        m.code_result(
            CodeEvaluated(
                session_id=sid,
                submission_id=uuid4(),
                problem_id=uuid4(),
                kind=SubmissionKind.SUBMIT,
                status=SubmissionStatus.TIMEOUT,
                passed=0,
                total=4,
                failing=[],
                llm_summary="x",
                ts_ms=4,
            )
        ),
        m.session_notice(
            NoticeRaised(session_id=sid, level="error", code="llm_unavailable", message="m")
        ),
        m.tts_fallback(AgentId.HR, "Take your time."),
        m.session_ending(SessionEnding(session_id=sid, reason=EndReason.TIME_LIMIT, in_ms=5000)),
    ]
    for payload in payloads:
        server_message_adapter.validate_python(payload)


def test_client_messages_validate_from_the_rtvi_data_shape() -> None:
    client_message_adapter.validate_python({"type": "client.ready"})
    client_message_adapter.validate_python({"type": "editor.focus", "focused": True})
    client_message_adapter.validate_python({"type": "candidate.request_repeat"})
    client_message_adapter.validate_python({"type": "candidate.end_session"})
