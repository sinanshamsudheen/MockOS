"""Session lifecycle: create, admission, ownership, end, disconnect and resume."""

import asyncio
from datetime import timedelta

import pytest

from mockos.modules.interview.application.errors import (
    AccessExpiredError,
    CapacityFullError,
    DailyLimitReachedError,
    MaintenanceError,
    ProfileRequiredError,
    ResumeNotAllowedError,
    SessionAlreadyActiveError,
    SessionNotLiveError,
)
from mockos.modules.interview.application.ports import TranscriptRow
from mockos.modules.interview.application.public import TranscriptAppend
from mockos.shared.errors import InvalidRequestError, NotFoundError
from mockos.shared.events import (
    AccountDeleted,
    SessionEnded,
    SessionEnding,
    SessionInterrupted,
    SessionStarted,
)
from mockos.shared.types import (
    Branch,
    EndReason,
    FocusTopic,
    InterviewMode,
    Phase,
    SessionStatus,
    Speaker,
)

from .conftest import Harness, make_config, make_ctx, uid


def _segment(
    text: str, start: int, end: int, speaker: Speaker = Speaker.CANDIDATE
) -> TranscriptAppend:
    return TranscriptAppend(speaker=speaker, text=text, start_ms=start, end_ms=end)


def _events(h: Harness, kind: type) -> list[object]:
    return [e for e in h.events if isinstance(e, kind)]


async def test_create_persists_created_row_with_config_snapshot(harness: Harness) -> None:
    """FR-MODE-1: a created session stores the phase plan and thresholds it will run with."""
    owner, sid = await harness.new_candidate_session()
    row = await harness.sessions.get(sid)
    assert row is not None
    assert row.status == SessionStatus.CREATED
    assert row.user_id == owner
    plan = row.config["plan"]
    assert isinstance(plan, dict)
    assert row.config["time_limit_ms"] == 49 * 60_000
    assert row.config["models"] == {"spoken": "m-spoken", "fast": "m-fast", "report": "m-report"}


async def test_config_snapshot_uses_configured_comfort_alpha(make_harness) -> None:  # type: ignore[no-untyped-def]
    """FR-VOICE-3: the EMA alpha comes from COMFORT_EMA_ALPHA, not a constant."""
    h = make_harness(config=make_config(comfort_alpha=0.25))
    _, sid = await h.new_candidate_session()
    row = await h.sessions.get(sid)
    assert row is not None
    assert row.config["comfort_alpha"] == 0.25


async def test_create_returns_ice_servers_and_expiry(harness: Harness) -> None:
    """Create returns STUN/TURN config and an expiry from TURN_TTL_S."""
    owner = uid()
    dto = await harness.service.create_session(
        owner,
        mode=InterviewMode.FOCUS,
        branch=Branch.CS,
        company_slug=None,
        focus_topic=FocusTopic.DSA,
    )
    assert dto.ice_servers[0].urls == ["stun:turn.test:3478"]
    assert dto.expires_at == harness.wall.now + timedelta(seconds=7200)


async def test_create_focus_requires_topic(harness: Harness) -> None:
    with pytest.raises(InvalidRequestError):
        await harness.service.create_session(
            uid(), mode=InterviewMode.FOCUS, branch=Branch.CS, company_slug=None, focus_topic=None
        )


async def test_create_company_mode_requires_company(harness: Harness) -> None:
    with pytest.raises(InvalidRequestError):
        await harness.service.create_session(
            uid(), mode=InterviewMode.COMPANY, branch=Branch.CS, company_slug=None, focus_topic=None
        )


async def test_create_unknown_company_is_rejected(harness: Harness) -> None:
    with pytest.raises(InvalidRequestError):
        await harness.service.create_session(
            uid(),
            mode=InterviewMode.COMPANY,
            branch=Branch.CS,
            company_slug="nope",
            focus_topic=None,
        )


async def test_create_without_profile_is_forbidden(harness: Harness) -> None:
    harness.identity.ctx = None
    with pytest.raises(ProfileRequiredError):
        await harness.new_candidate_session()


async def test_create_with_expired_access_is_forbidden(harness: Harness) -> None:
    """FR-ACC: access window expired -> 403 access_expired."""
    harness.identity.ctx = make_ctx(has_access=False)
    with pytest.raises(AccessExpiredError):
        await harness.new_candidate_session()


async def test_daily_limit_blocks_fourth_session_but_admin_is_exempt(harness: Harness) -> None:
    """NFR-COST-1 / SECURITY §3: SESSIONS_PER_USER_PER_DAY; admins are exempt."""
    owner = uid()
    for _ in range(3):
        await harness.new_candidate_session(owner)
    with pytest.raises(DailyLimitReachedError):
        await harness.new_candidate_session(owner)
    harness.identity.ctx = make_ctx(is_admin=True)
    await harness.new_candidate_session(owner)


async def test_maintenance_mode_blocks_create(make_harness) -> None:  # type: ignore[no-untyped-def]
    """SECURITY §3: MAINTENANCE_MODE -> 503 maintenance."""
    h = make_harness(config=make_config(maintenance_mode=True))
    with pytest.raises(MaintenanceError):
        await h.new_candidate_session()


async def test_corpus_eligible_snapshots_consent(harness: Harness) -> None:
    """NFR-PRIV-1: corpus_eligible is the consent value at session creation."""
    harness.identity.ctx = make_ctx(corpus_consent=True)
    _, sid = await harness.new_candidate_session()
    row = await harness.sessions.get(sid)
    assert row is not None
    assert row.corpus_eligible is True


async def test_capacity_full_returns_503_with_retry_after(harness: Harness) -> None:
    """NFR-CAP-1: MAX_CONCURRENT_SESSIONS=2; the third attach gets capacity_full + Retry-After."""
    first, second, third = [await harness.new_candidate_session() for _ in range(3)]
    await harness.service.attach_pipeline(first[1], first[0])
    await harness.service.attach_pipeline(second[1], second[0])
    owner, sid = third
    with pytest.raises(CapacityFullError) as info:
        await harness.service.attach_pipeline(sid, owner)
    assert info.value.status == 503
    assert info.value.retry_after_s == 60


async def test_one_active_session_per_user(harness: Harness) -> None:
    """409 session_already_active: a second live session for the same user is refused."""
    owner, first = await harness.new_candidate_session()
    await harness.service.attach_pipeline(first, owner)
    with pytest.raises(SessionAlreadyActiveError):
        await harness.new_candidate_session(owner)


async def test_concurrent_attaches_admit_exactly_capacity(harness: Harness) -> None:
    """NFR-CAP-1: racing attaches cannot both pass the capacity check."""
    pairs = [await harness.new_candidate_session() for _ in range(3)]
    results = await asyncio.gather(
        *(harness.service.attach_pipeline(sid, owner) for owner, sid in pairs),
        return_exceptions=True,
    )
    admitted = [r for r in results if not isinstance(r, BaseException)]
    failed = [r for r in results if isinstance(r, CapacityFullError)]
    assert len(admitted) == 2
    assert len(failed) == 1
    assert harness.registry.active_count == 2


async def test_attach_by_other_user_is_not_found(harness: Harness) -> None:
    """Ownership: another user's session is a 404, never a 403."""
    _, sid = await harness.new_candidate_session()
    with pytest.raises(NotFoundError):
        await harness.service.attach_pipeline(sid, uid())


async def test_attach_marks_active_and_publishes_started(harness: Harness) -> None:
    owner, sid = await harness.new_candidate_session()
    live = await harness.service.attach_pipeline(sid, owner)
    await harness.settle()
    row = await harness.sessions.get(sid)
    assert row is not None
    assert row.status == SessionStatus.ACTIVE
    assert row.started_at is not None
    assert live.resumed_from_ms == 0
    assert _events(harness, SessionStarted)


async def test_end_is_idempotent_and_starts_one_report(harness: Harness) -> None:
    """Race: user end and time-limit end both fire; exactly one SessionEnded and one report."""
    owner, sid = await harness.new_candidate_session()
    await harness.service.attach_pipeline(sid, owner)
    await asyncio.gather(
        harness.service.end_session(sid, EndReason.USER),
        harness.service.end_session(sid, EndReason.TIME_LIMIT),
    )
    await harness.settle()
    assert len(_events(harness, SessionEnded)) == 1
    assert len(harness.evaluation.reports) == 1
    row = await harness.sessions.get(sid)
    assert row is not None
    assert row.status == SessionStatus.ENDED
    assert row.duration_ms is not None


async def test_end_writes_final_checkpoint_and_latency_stats(harness: Harness) -> None:
    """end_session: final checkpoint, status ended, latency_stats aggregation (NFR-LAT-1)."""
    from mockos.modules.interview.application.public import TurnLatency

    owner, sid = await harness.new_candidate_session()
    await harness.service.attach_pipeline(sid, owner)
    harness.service.record_turn_latency(
        sid, TurnLatency(eot_ms=1000, first_audio_ms=1400, eager_eot_ms=900, speculation_hit=True)
    )
    harness.service.record_turn_latency(sid, TurnLatency(eot_ms=5000, first_audio_ms=6200))
    await harness.service.end_session(sid, EndReason.USER)
    row = await harness.sessions.get(sid)
    assert row is not None
    assert row.latency_stats is not None
    assert row.latency_stats["turns"] == 2
    assert row.latency_stats["p50_ms"] == 400.0
    assert row.latency_stats["speculation_hit_rate"] == 1.0
    assert sid in harness.checkpoints.rows


async def test_time_limit_publishes_warning_then_ends_with_time_limit(make_harness) -> None:  # type: ignore[no-untyped-def]
    """FR-MODE-1: time limit -> SessionEnding, then end with reason time_limit."""

    async def immediate(_: float) -> None:
        await asyncio.sleep(0)

    h = make_harness(limit_sleep=immediate)
    owner, sid = await h.new_candidate_session()
    await h.service.attach_pipeline(sid, owner)
    await h.settle()
    assert _events(h, SessionEnding)
    ended = _events(h, SessionEnded)
    assert len(ended) == 1
    assert isinstance(ended[0], SessionEnded)
    assert ended[0].reason == EndReason.TIME_LIMIT


async def test_disconnect_then_grace_interrupts_session(harness: Harness) -> None:
    """NFR-REL-1: no reconnect within RECONNECT_GRACE_S -> checkpoint + interrupted."""
    owner, sid = await harness.new_candidate_session()
    await harness.service.attach_pipeline(sid, owner)
    await harness.service.on_transport_disconnected(sid)
    await harness.settle()
    row = await harness.sessions.get(sid)
    assert row is not None
    assert row.status == SessionStatus.INTERRUPTED
    assert harness.registry.get(sid) is None
    assert _events(harness, SessionInterrupted)


async def test_reconnect_within_grace_keeps_session_live(make_harness) -> None:  # type: ignore[no-untyped-def]
    """NFR-REL-1: a reconnect inside the grace window cancels the interrupt."""

    async def slow(_: float) -> None:
        await asyncio.Event().wait()

    h = make_harness(grace_sleep=slow)
    owner, sid = await h.new_candidate_session()
    await h.service.attach_pipeline(sid, owner)
    await h.service.on_transport_disconnected(sid)
    await h.service.on_transport_connected(sid)
    await h.settle()
    assert h.registry.get(sid) is not None
    row = await h.sessions.get(sid)
    assert row is not None
    assert row.status == SessionStatus.ACTIVE


async def test_disconnect_checkpoint_refreshes_same_version(harness: Harness) -> None:
    """Final checkpoint shares the last turn's version; '>=' upsert must refresh updated_at.

    Turn at T0, disconnect at T0+25s. The final checkpoint is version 1 with updated_at T0+25s.
    Resume at T0+40s: checkpoint age 15s is within RESUME_MAX_CHECKPOINT_AGE_S (30s).
    """
    owner, sid = await harness.new_candidate_session()
    await harness.service.attach_pipeline(sid, owner)
    harness.service.append_transcript(sid, _segment("answer", 0, 1000))
    await harness.settle()
    harness.wall.now = harness.wall.now + timedelta(seconds=25)
    await harness.service.on_transport_disconnected(sid)
    await harness.settle()
    harness.wall.now = harness.wall.now + timedelta(seconds=15)
    dto = await harness.service.resume_session(owner, sid)
    assert dto.resumed_from_ms == 1000


async def test_resume_rejects_stale_checkpoint(harness: Harness) -> None:
    """Checkpoint older than RESUME_MAX_CHECKPOINT_AGE_S cannot be resumed."""
    owner, sid = await harness.new_candidate_session()
    await harness.service.attach_pipeline(sid, owner)
    harness.service.append_transcript(sid, _segment("answer", 0, 1000))
    await harness.settle()
    await harness.service.on_transport_disconnected(sid)
    await harness.settle()
    harness.wall.now = harness.wall.now + timedelta(seconds=31)
    with pytest.raises(ResumeNotAllowedError):
        await harness.service.resume_session(owner, sid)


async def test_resume_continues_seq_after_persisted_rows(harness: Harness) -> None:
    """Seq after resume is max persisted seq + 1, so (session, seq) never swallows turns."""
    owner, sid = await harness.new_candidate_session()
    await harness.service.attach_pipeline(sid, owner)
    harness.service.append_transcript(sid, _segment("one", 0, 1000))
    await harness.settle()
    await harness.service.on_transport_disconnected(sid)
    await harness.settle()
    # Write-behind got ahead of the checkpoint: rows 1 and 2 exist, checkpoint version is 1.
    rows = [
        TranscriptRow(
            seq=1,
            speaker=Speaker.TECHNICAL,
            text="q",
            start_ms=1000,
            end_ms=1500,
            interrupted=False,
            phase=Phase.INTRO,
        ),
        TranscriptRow(
            seq=2,
            speaker=Speaker.CANDIDATE,
            text="a",
            start_ms=1500,
            end_ms=2500,
            interrupted=False,
            phase=Phase.INTRO,
        ),
    ]
    await harness.transcripts.insert_many(sid, rows)
    await harness.service.resume_session(owner, sid)
    seq = harness.service.append_transcript(sid, _segment("three", 3000, 4000))
    assert seq == 3


async def test_end_owned_session_rejects_created_session(harness: Harness) -> None:
    owner, sid = await harness.new_candidate_session()
    with pytest.raises(SessionNotLiveError):
        await harness.service.end_owned_session(owner, sid)  # created -> not live


async def test_end_of_created_session_is_not_live(harness: Harness) -> None:
    _owner, sid = await harness.new_candidate_session()
    with pytest.raises(SessionNotLiveError):
        await harness.service.end_session(sid, EndReason.USER)


async def test_transcript_persistence_failure_keeps_session_live(harness: Harness) -> None:
    """NFR-REL-1: a DB failure on lifecycle write does not kill the live session."""
    owner, sid = await harness.new_candidate_session()
    await harness.service.attach_pipeline(sid, owner)
    harness.sessions.fail = True
    await harness.service.end_session(sid, EndReason.USER)
    assert harness.registry.get(sid) is None
    assert harness.service._queue.pending >= 1


async def test_account_deletion_stops_the_live_session(harness: Harness) -> None:
    """FR-ACC-5: deleting the account ends its live session instead of writing to deleted rows."""
    owner, sid = await harness.new_candidate_session(company_slug=None)
    await harness.service.attach_pipeline(sid, owner)
    await harness.settle()
    assert await harness.service.active_session_count() == 1
    await harness.service.handle_account_deleted(AccountDeleted(user_id=owner))
    assert await harness.service.active_session_count() == 0
