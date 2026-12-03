"""Application tests for VoiceService with fakes: offer flow, ownership (404 for another
user), event -> RTVI mapping, client commands, TURN minting (FR-VOICE-1/5/7, FR-UI-3/6/7,
SECURITY §1)."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest

from mockos.modules.voice.application.pipeline_factory import PipelineFactory
from mockos.modules.voice.application.ports import (
    ClientCommand,
    IceCandidateIn,
    IceCandidatesRequest,
    SpeechConfig,
)
from mockos.modules.voice.application.services import VoiceService
from mockos.modules.voice.application.turn import TurnConfig
from mockos.shared.errors import ConflictError, NotFoundError
from mockos.shared.events import (
    CodeEvaluated,
    NoticeRaised,
    PhaseChanged,
    SessionEnded,
    SessionInterrupted,
    TurnScored,
)
from mockos.shared.types import (
    EndReason,
    Phase,
    SessionId,
    SubmissionKind,
    SubmissionStatus,
    UserId,
    new_id,
)

from .fakes import FakeInterview, FakeRuntimeFactory, FakeSignaling, offer

SPEECH = SpeechConfig(
    flux_model="flux-general-en",
    eager_eot_threshold=0.55,
    eot_threshold=0.7,
    eot_timeout_ms=5000,
    keyterms=("trie",),
    speculation_min_confidence=0.7,
    speculation_max_filler_append=3,
    fillers=("um", "so"),
    audio_in_sample_rate=16000,
    tts_first_byte_timeout_s=2.0,
    silence_nudge_ms=8000,
    silence_skip_ms=30000,
    spoken_max_words=60,
    llm_model="m",
    tts_model="t",
    llm_retry_backoff_s=(0.2, 0.5, 1.2),
    llm_retry_after_cap_s=60.0,
)
TURN = TurnConfig(host="turn.test", turn_port=3478, turns_port=5349, ttl_s=7200, secret="s3cret")


class Harness:
    def __init__(self) -> None:
        self.owner = UserId(new_id())
        self.session = SessionId(new_id())
        self.interview = FakeInterview(self.owner, self.session)
        self.signaling = FakeSignaling()
        self.runtimes = FakeRuntimeFactory()
        self.service = VoiceService(
            interview=self.interview,
            signaling=self.signaling,
            pipeline_factory=PipelineFactory(self.runtimes),
            speech=SPEECH,
            turn=TURN,
            now_unix=lambda: 1_700_000_000.0,
        )

    async def start(self) -> str:
        answer = await self.service.create_offer(self.owner, self.session, offer())
        await asyncio.sleep(0)
        return answer.pc_id


@pytest.fixture
def h() -> Harness:
    return Harness()


async def test_new_offer_attaches_and_starts_one_pipeline(h: Harness) -> None:
    """FR-VOICE-1: the first offer for an owned session starts its pipeline."""
    pc_id = await h.start()
    assert pc_id == "pc-1"
    assert h.interview.attached == [h.session]
    assert len(h.runtimes.runtimes) == 1
    assert h.service.active_pipelines() == 1


async def test_another_users_session_is_not_found_and_not_attached(h: Harness) -> None:
    """SECURITY §1: user B gets 404 for user A's session; nothing is attached."""
    with pytest.raises(NotFoundError):
        await h.service.create_offer(UserId(new_id()), h.session, offer())
    assert h.interview.attached == []
    assert h.service.active_pipelines() == 0


async def test_unknown_session_is_not_found(h: Harness) -> None:
    with pytest.raises(NotFoundError):
        await h.service.create_offer(h.owner, SessionId(new_id()), offer())


async def test_second_new_offer_for_live_session_conflicts(h: Harness) -> None:
    await h.start()
    with pytest.raises(ConflictError):
        await h.service.create_offer(h.owner, h.session, offer())
    assert len(h.runtimes.runtimes) == 1


async def test_known_pc_id_renegotiates_without_a_new_pipeline(h: Harness) -> None:
    pc_id = await h.start()
    answer = await h.service.create_offer(h.owner, h.session, offer(pc_id))
    assert answer.pc_id == pc_id
    assert h.interview.attached == [h.session]
    assert len(h.runtimes.runtimes) == 1


async def test_known_pc_id_of_another_user_is_not_found(h: Harness) -> None:
    pc_id = await h.start()
    with pytest.raises(NotFoundError):
        await h.service.create_offer(UserId(new_id()), h.session, offer(pc_id))


async def test_ice_candidates_checked_for_owner(h: Harness) -> None:
    pc_id = await h.start()
    req = IceCandidatesRequest(
        pc_id=pc_id,
        candidates=[IceCandidateIn(candidate="candidate:1", sdp_mid="0", sdp_mline_index=0)],
    )
    with pytest.raises(NotFoundError):
        await h.service.add_ice_candidates(UserId(new_id()), h.session, req)
    assert h.signaling.ice == []
    await h.service.add_ice_candidates(h.owner, h.session, req)
    assert h.signaling.ice[0][0] == pc_id


async def test_phase_change_is_mapped_to_rtvi_message_for_its_session_only(h: Harness) -> None:
    """FR-UI-3/NFR-LAT-4: shared PhaseChanged -> phase.change payload; other sessions ignored."""
    await h.start()
    runtime = h.runtimes.runtimes[0]
    await h.service.on_phase_changed(
        PhaseChanged(session_id=h.session, phase=Phase.DSA, ends_at_ms=600_000, ts_ms=1234)
    )
    await h.service.on_phase_changed(
        PhaseChanged(session_id=SessionId(new_id()), phase=Phase.HR, ends_at_ms=1, ts_ms=1)
    )
    assert runtime.sent == [
        {"type": "phase.change", "phase": "dsa", "ends_at_ms": 600_000, "ts_ms": 1234}
    ]


async def test_metrics_code_and_notice_events_are_forwarded(h: Harness) -> None:
    """NFR-REL-1: degradation notices (session.notice) reach the client."""
    """FR-UI-6/FR-UI-7: metrics.update, code.result, session.notice."""
    await h.start()
    runtime = h.runtimes.runtimes[0]
    await h.service.on_turn_scored(
        TurnScored(
            session_id=h.session,
            seq=1,
            quality=0.8,
            comfort=0.2,
            confidence=0.9,
            clarity=0.7,
            technical_accuracy=0.6,
            ts_ms=5,
        )
    )
    submission = uuid4()
    await h.service.on_code_evaluated(
        CodeEvaluated(
            session_id=h.session,
            submission_id=submission,
            problem_id=uuid4(),
            kind=SubmissionKind.RUN,
            status=SubmissionStatus.OK,
            passed=2,
            total=3,
            failing=["case 3"],
            llm_summary="<code_result/>",
            ts_ms=9,
        )
    )
    await h.service.on_notice_raised(
        NoticeRaised(
            session_id=h.session, level="warning", code="tts_fallback", message="Using system voice"
        )
    )
    assert runtime.sent[0] == {
        "type": "metrics.update",
        "confidence": 0.9,
        "clarity": 0.7,
        "technical_accuracy": 0.6,
        "ts_ms": 5,
    }
    assert runtime.sent[1] == {
        "type": "code.result",
        "submission_id": str(submission),
        "kind": "run",
        "passed": 2,
        "total": 3,
        "failing": ["case 3"],
        "status": "ok",
        "ts_ms": 9,
    }
    assert runtime.sent[2] == {
        "type": "session.notice",
        "level": "warning",
        "code": "tts_fallback",
        "message": "Using system voice",
    }


async def test_session_ended_stops_and_forgets_the_pipeline(h: Harness) -> None:
    await h.start()
    runtime = h.runtimes.runtimes[0]
    await h.service.on_session_ended(
        SessionEnded(session_id=h.session, user_id=h.owner, reason=EndReason.USER, at=_now())
    )
    assert runtime.stopped
    assert h.service.active_pipelines() == 0


async def test_interrupted_session_drops_pipeline_so_resume_can_attach(h: Harness) -> None:
    """A reconnect-grace interruption must free the session for a resumed pipeline (no 409)."""
    await h.start()
    runtime = h.runtimes.runtimes[0]
    await h.service.on_session_interrupted(SessionInterrupted(session_id=h.session))
    assert runtime.stopped
    assert h.service.active_pipelines() == 0
    answer = await h.service.create_offer(h.owner, h.session, offer(pc_id=None))
    assert answer.pc_id


async def test_finished_pipeline_leaves_the_registry(h: Harness) -> None:
    await h.start()
    runtime = h.runtimes.runtimes[0]
    await h.service.on_session_ended(
        SessionEnded(session_id=h.session, user_id=h.owner, reason=EndReason.ERROR, at=_now())
    )
    await asyncio.sleep(0)
    assert runtime.stopped
    assert h.service.active_pipelines() == 0


async def test_client_commands_drive_runtime_and_interview(h: Harness) -> None:
    await h.start()
    runtime = h.runtimes.runtimes[0]
    await h.service.on_client_command(h.session, ClientCommand(kind="client.ready"))
    await h.service.on_client_command(h.session, ClientCommand(kind="candidate.request_repeat"))
    await h.service.on_client_command(h.session, ClientCommand(kind="editor.focus", focused=True))
    await h.service.on_client_command(h.session, ClientCommand(kind="candidate.end_session"))
    assert runtime.commands == ["start_intro", "repeat_last"]
    assert h.interview.focus == [(h.session, True)]
    assert h.interview.ended == [(h.session, EndReason.USER)]


async def test_transport_hooks_forward_to_interview(h: Harness) -> None:
    await h.service.on_transport_connected(h.session)
    await h.service.on_transport_disconnected(h.session)
    assert h.interview.connected == [h.session]
    assert h.interview.disconnected == [h.session]


async def test_ice_servers_are_minted_with_ephemeral_turn_credentials(h: Harness) -> None:
    """VOICE_PIPELINE §8: stun + turn(udp) + turns(tcp), TURN credentials expire."""
    servers = h.service.mint_ice_servers(h.session)
    assert [s.urls for s in servers] == [
        ["stun:turn.test:3478"],
        ["turn:turn.test:3478?transport=udp"],
        ["turns:turn.test:5349?transport=tcp"],
    ]
    assert servers[1].username == f"{1_700_000_000 + 7200}:{h.session}"
    assert servers[0].credential is None


async def test_stun_only_without_turn_secret() -> None:
    h = Harness()
    service = VoiceService(
        interview=h.interview,
        signaling=h.signaling,
        pipeline_factory=PipelineFactory(h.runtimes),
        speech=SPEECH,
        turn=TurnConfig(host="turn.test", turn_port=3478, turns_port=5349, ttl_s=7200, secret=None),
    )
    assert [s.urls for s in service.mint_ice_servers(h.session)] == [["stun:turn.test:3478"]]


def _now():
    from datetime import UTC, datetime

    return datetime.now(UTC)
