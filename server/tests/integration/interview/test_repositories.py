"""SQL repositories against Postgres: keyset paging, lifecycle, checkpoints, transcripts."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from mockos.modules.interview.application.ports import (
    CheckpointRecord,
    SessionRecord,
    TranscriptRow,
)
from mockos.modules.interview.persistence.repositories import (
    SqlCheckpointRepository,
    SqlSessionRepository,
    SqlTranscriptRepository,
)
from mockos.shared.db import SessionFactory
from mockos.shared.types import (
    Branch,
    InterviewMode,
    Phase,
    SessionId,
    SessionStatus,
    Speaker,
    UserId,
    new_id,
)

BASE = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)


def _session(
    user: UserId, offset_min: int, status: SessionStatus = SessionStatus.CREATED
) -> SessionRecord:
    return SessionRecord(
        id=SessionId(new_id()),
        user_id=user,
        mode=InterviewMode.FOCUS,
        focus_topic=None,
        company_slug=None,
        branch=Branch.CS,
        status=status,
        config={"plan": {"x": 1}},
        started_at=None,
        ended_at=None,
        duration_ms=None,
        latency_stats=None,
        corpus_eligible=False,
        created_at=BASE + timedelta(minutes=offset_min),
    )


async def test_session_round_trip_keeps_owner_and_config(
    clean_db: SessionFactory, make_user
) -> None:  # type: ignore[no-untyped-def]
    """FR-MODE-2: a created session is stored with its owner and config snapshot."""
    user = await make_user()
    repo = SqlSessionRepository(clean_db)
    record = _session(user, 0)
    await repo.insert(record)
    loaded = await repo.get(record.id)
    assert loaded is not None
    assert loaded.user_id == user
    assert loaded.config == {"plan": {"x": 1}}
    assert loaded.status == SessionStatus.CREATED


async def test_list_page_is_keyset_paginated_newest_first(
    clean_db: SessionFactory, make_user
) -> None:  # type: ignore[no-untyped-def]
    """Keyset pagination on (created_at, id) returns every row exactly once."""
    user = await make_user()
    repo = SqlSessionRepository(clean_db)
    records = [_session(user, i) for i in range(5)]
    for record in records:
        await repo.insert(record)
    seen: list[UUID] = []
    after = None
    for _ in range(5):
        page = await repo.list_page(user, 2, after)
        if not page:
            break
        seen.extend(r.id for r in page)
        last = page[-1]
        after = (last.created_at, last.id)
    assert seen == [r.id for r in sorted(records, key=lambda r: (r.created_at, r.id), reverse=True)]


async def test_list_page_only_returns_own_sessions(clean_db: SessionFactory, make_user) -> None:  # type: ignore[no-untyped-def]
    mine, theirs = await make_user(), await make_user()
    repo = SqlSessionRepository(clean_db)
    await repo.insert(_session(mine, 0))
    await repo.insert(_session(theirs, 1))
    rows = await repo.list_page(mine, 10, None)
    assert [r.user_id for r in rows] == [mine]


async def test_count_created_since_counts_only_recent_rows(
    clean_db: SessionFactory, make_user
) -> None:  # type: ignore[no-untyped-def]
    """SESSIONS_PER_USER_PER_DAY is enforced by counting rows created since a cutoff."""
    user = await make_user()
    repo = SqlSessionRepository(clean_db)
    await repo.insert(_session(user, 0))
    await repo.insert(_session(user, 120))
    assert await repo.count_created_since(user, BASE + timedelta(minutes=60)) == 1


async def test_update_lifecycle_persists_status_and_stats(
    clean_db: SessionFactory, make_user
) -> None:  # type: ignore[no-untyped-def]
    user = await make_user()
    repo = SqlSessionRepository(clean_db)
    record = _session(user, 0)
    await repo.insert(record)
    ended = record.model_copy(
        update={
            "status": SessionStatus.ENDED,
            "ended_at": BASE + timedelta(minutes=30),
            "duration_ms": 1_800_000,
            "latency_stats": {"p50_ms": 500.0, "samples_ms": [400, 600]},
        }
    )
    await repo.update_lifecycle(ended)
    loaded = await repo.get(record.id)
    assert loaded is not None
    assert loaded.status == SessionStatus.ENDED
    assert loaded.duration_ms == 1_800_000
    assert loaded.latency_stats == {"p50_ms": 500.0, "samples_ms": [400, 600]}
    recent = await repo.list_recent(10)
    assert [r.id for r in recent] == [record.id]


async def test_mark_stale_active_interrupted(clean_db: SessionFactory, make_user) -> None:  # type: ignore[no-untyped-def]
    """Startup recovery: active rows left by a crash become interrupted (ARCHITECTURE §2.3)."""
    user = await make_user()
    repo = SqlSessionRepository(clean_db)
    active = _session(user, 0, SessionStatus.ACTIVE)
    created = _session(user, 1, SessionStatus.CREATED)
    await repo.insert(active)
    await repo.insert(created)
    assert await repo.mark_stale_active_interrupted() == 1
    active_row = await repo.get(active.id)
    created_row = await repo.get(created.id)
    assert active_row is not None
    assert created_row is not None
    assert active_row.status == SessionStatus.INTERRUPTED
    assert created_row.status == SessionStatus.CREATED


async def test_delete_cascades_checkpoints_and_transcripts(
    clean_db: SessionFactory, make_user
) -> None:  # type: ignore[no-untyped-def]
    user = await make_user()
    sessions = SqlSessionRepository(clean_db)
    checkpoints = SqlCheckpointRepository(clean_db)
    transcripts = SqlTranscriptRepository(clean_db)
    record = _session(user, 0)
    await sessions.insert(record)
    await checkpoints.upsert_if_newer(
        CheckpointRecord(session_id=record.id, version=1, state={}, updated_at=BASE)
    )
    await transcripts.insert_many(record.id, [_row(0)])
    await sessions.delete(record.id)
    assert await checkpoints.get(record.id) is None
    assert await transcripts.list_for_session(record.id) == []


async def test_checkpoint_upsert_is_newer_or_equal_only(
    clean_db: SessionFactory, make_user
) -> None:  # type: ignore[no-untyped-def]
    """Older versions never overwrite; equal versions refresh updated_at (final checkpoint)."""
    user = await make_user()
    sessions = SqlSessionRepository(clean_db)
    checkpoints = SqlCheckpointRepository(clean_db)
    record = _session(user, 0)
    await sessions.insert(record)
    sid = record.id
    await checkpoints.upsert_if_newer(
        CheckpointRecord(session_id=sid, version=2, state={"v": 2}, updated_at=BASE)
    )
    await checkpoints.upsert_if_newer(
        CheckpointRecord(session_id=sid, version=1, state={"v": 1}, updated_at=BASE)
    )
    stored = await checkpoints.get(sid)
    assert stored is not None
    assert stored.version == 2
    assert stored.state == {"v": 2}
    later = BASE + timedelta(seconds=25)
    await checkpoints.upsert_if_newer(
        CheckpointRecord(session_id=sid, version=2, state={"v": 2, "final": True}, updated_at=later)
    )
    refreshed = await checkpoints.get(sid)
    assert refreshed is not None
    assert refreshed.updated_at == later
    assert refreshed.state == {"v": 2, "final": True}


async def test_retention_sweep_deletes_checkpoints_of_old_ended_sessions(
    clean_db: SessionFactory, make_user
) -> None:  # type: ignore[no-untyped-def]
    """CHECKPOINT_RETENTION_DAYS: checkpoints of sessions ended before the cutoff are deleted."""
    user = await make_user()
    sessions = SqlSessionRepository(clean_db)
    checkpoints = SqlCheckpointRepository(clean_db)
    old = _session(user, 0).model_copy(update={"status": SessionStatus.ENDED, "ended_at": BASE})
    fresh = _session(user, 1).model_copy(
        update={"status": SessionStatus.ENDED, "ended_at": BASE + timedelta(days=10)}
    )
    await sessions.insert(old)
    await sessions.insert(fresh)
    for record in (old, fresh):
        await checkpoints.upsert_if_newer(
            CheckpointRecord(session_id=record.id, version=1, state={}, updated_at=BASE)
        )
    deleted = await checkpoints.delete_for_sessions_ended_before(BASE + timedelta(days=7))
    assert deleted == 1
    assert await checkpoints.get(old.id) is None
    assert await checkpoints.get(fresh.id) is not None


async def test_transcript_insert_is_idempotent_and_ordered(
    clean_db: SessionFactory, make_user
) -> None:  # type: ignore[no-untyped-def]
    """NFR-REL-1: re-inserting a seq is a no-op; list is ordered by seq; word blobs round-trip."""
    user = await make_user()
    sessions = SqlSessionRepository(clean_db)
    transcripts = SqlTranscriptRepository(clean_db)
    record = _session(user, 0)
    await sessions.insert(record)
    rows = [_row(1), _row(0, words=b"\x01\x02")]
    await transcripts.insert_many(record.id, rows)
    await transcripts.insert_many(record.id, [_row(1, text="duplicate")])
    listed = await transcripts.list_for_session(record.id)
    assert [r.seq for r in listed] == [0, 1]
    assert listed[0].words == b"\x01\x02"
    assert listed[1].text == "t1"


def _row(seq: int, *, text: str | None = None, words: bytes | None = None) -> TranscriptRow:
    return TranscriptRow(
        seq=seq,
        speaker=Speaker.CANDIDATE,
        text=text or f"t{seq}",
        start_ms=seq * 1000,
        end_ms=seq * 1000 + 900,
        interrupted=False,
        phase=Phase.DSA,
        words=words,
    )
