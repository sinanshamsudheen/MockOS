"""Write-behind queue: bounded buffer, overflow policy, degradation notices (ARCHITECTURE.md §6)."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from mockos.modules.interview.application.ports import (
    CheckpointRecord,
    SessionRecord,
    TranscriptRow,
)
from mockos.modules.interview.application.write_behind import WriteBehindQueue
from mockos.shared.events import EventBus, NoticeRaised
from mockos.shared.types import (
    Branch,
    InterviewMode,
    Phase,
    SessionId,
    SessionStatus,
    Speaker,
    UserId,
)

NOW = datetime(2026, 12, 3, tzinfo=UTC)


async def _settle() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


class RecordingPersister:
    def __init__(self) -> None:
        self.saved: list[str] = []
        self.fail = False

    async def save_transcript(self, session_id: SessionId, rows: list[TranscriptRow]) -> None:
        self._check()
        self.saved.append(f"transcript:{len(rows)}")

    async def save_checkpoint(self, record: CheckpointRecord) -> None:
        self._check()
        self.saved.append(f"checkpoint:{record.version}")

    async def save_session(self, record: SessionRecord) -> None:
        self._check()
        self.saved.append(f"session:{record.status.value}")

    def _check(self) -> None:
        if self.fail:
            raise ConnectionError("db down")


def _row(seq: int) -> TranscriptRow:
    return TranscriptRow(
        seq=seq,
        speaker=Speaker.HR,
        text=f"t{seq}",
        start_ms=0,
        end_ms=1,
        interrupted=False,
        phase=Phase.INTRO,
    )


def _checkpoint(session: SessionId, version: int) -> CheckpointRecord:
    return CheckpointRecord(session_id=session, version=version, state={}, updated_at=NOW)


def _session(session: SessionId, status: SessionStatus) -> SessionRecord:
    return SessionRecord(
        id=session,
        user_id=UserId(uuid4()),
        mode=InterviewMode.FULL_PANEL,
        focus_topic=None,
        company_slug=None,
        branch=Branch.CS,
        status=status,
        config={},
        started_at=None,
        ended_at=None,
        duration_ms=None,
        latency_stats=None,
        corpus_eligible=False,
        created_at=NOW,
    )


def _queue(
    max_items: int = 100, bus: EventBus | None = None
) -> tuple[WriteBehindQueue, RecordingPersister, EventBus]:
    persister = RecordingPersister()
    bus = bus or EventBus()
    queue = WriteBehindQueue(persister=persister, bus=bus, max_items=max_items, retry_s=0)
    return queue, persister, bus


async def test_flush_persists_in_order_and_empties_queue() -> None:
    """NFR-REL-1: write-behind persists in enqueue order."""
    queue, persister, _ = _queue()
    sid = SessionId(uuid4())
    queue.enqueue_transcript(sid, _row(0))
    queue.enqueue_checkpoint(_checkpoint(sid, 1))
    assert await queue.flush_once() is True
    assert persister.saved == ["transcript:1", "checkpoint:1"]
    assert queue.pending == 0


async def test_consecutive_transcript_rows_are_coalesced() -> None:
    queue, persister, _ = _queue()
    sid = SessionId(uuid4())
    queue.enqueue_transcript(sid, _row(0))
    queue.enqueue_transcript(sid, _row(1))
    assert queue.pending == 1
    await queue.flush_once()
    assert persister.saved == ["transcript:2"]


async def test_checkpoints_are_coalesced_to_newest_per_session() -> None:
    """Overflow policy: only the newest checkpoint per session is kept."""
    queue, persister, _ = _queue()
    sid = SessionId(uuid4())
    queue.enqueue_checkpoint(_checkpoint(sid, 1))
    queue.enqueue_checkpoint(_checkpoint(sid, 2))
    assert queue.pending == 1
    await queue.flush_once()
    assert persister.saved == ["checkpoint:2"]


async def test_overflow_drops_oldest_droppable_and_marks_session_incomplete() -> None:
    """Overflow: the oldest non-transcript item is dropped; its session is marked incomplete."""
    queue, _, _ = _queue(max_items=2)
    sid_a, sid_b = SessionId(uuid4()), SessionId(uuid4())
    queue.enqueue_session(_session(sid_a, SessionStatus.ACTIVE))
    queue.enqueue_transcript(sid_b, _row(0))
    queue.enqueue_transcript(sid_b, _row(1))  # coalesces, still 2 items
    queue.enqueue_checkpoint(_checkpoint(sid_b, 2))  # full: drops the active-status write
    assert queue.incomplete(sid_a) is True
    assert queue.incomplete(sid_b) is False


async def test_transcript_is_never_dropped_even_when_full() -> None:
    """Overflow: transcript rows are protected. A buffer of only transcript grows past the bound."""
    queue, persister, _ = _queue(max_items=1)
    sid = SessionId(uuid4())
    queue.enqueue_transcript(sid, _row(0))
    other = SessionId(uuid4())
    queue.enqueue_transcript(other, _row(0))
    queue.enqueue_transcript(other, _row(1))
    assert queue.pending == 2
    assert queue.incomplete(sid) is False
    await queue.flush_once()
    assert persister.saved == ["transcript:1", "transcript:2"]


async def test_terminal_session_write_is_never_dropped() -> None:
    """A terminal status write (ended/interrupted) is protected, so it is kept even when full."""
    queue, persister, _ = _queue(max_items=1)
    sid = SessionId(uuid4())
    queue.enqueue_session(_session(sid, SessionStatus.ENDED))
    queue.enqueue_checkpoint(_checkpoint(sid, 3))
    assert queue.incomplete(sid) is True
    await queue.flush_once()
    assert "session:ended" in persister.saved


async def test_incoming_droppable_is_refused_when_only_protected_remain() -> None:
    queue, persister, _ = _queue(max_items=1)
    sid = SessionId(uuid4())
    queue.enqueue_transcript(sid, _row(0))
    queue.enqueue_checkpoint(_checkpoint(sid, 1))
    assert queue.pending == 1
    assert queue.incomplete(sid) is True
    await queue.flush_once()
    assert persister.saved == ["transcript:1"]


async def _capture_notices(bus: EventBus) -> list[NoticeRaised]:
    notices: list[NoticeRaised] = []

    async def capture(event: NoticeRaised) -> None:
        notices.append(event)

    bus.subscribe(NoticeRaised, capture)
    return notices


async def test_db_failure_keeps_items_and_publishes_one_notice_per_outage() -> None:
    """NFR-REL-1: failures keep items queued; db_degraded is published once per outage."""
    bus = EventBus()
    notices = await _capture_notices(bus)
    queue, persister, _ = _queue(bus=bus)
    sid = SessionId(uuid4())
    queue.enqueue_transcript(sid, _row(0))
    persister.fail = True
    assert await queue.flush_once() is False
    assert await queue.flush_once() is False
    await _settle()
    assert queue.degraded is True
    assert queue.pending == 1
    assert [n.code for n in notices] == ["db_degraded"]

    persister.fail = False
    assert await queue.flush_once() is True
    assert queue.degraded is False
    assert persister.saved == ["transcript:1"]


async def test_each_new_outage_publishes_a_new_notice() -> None:
    bus = EventBus()
    notices = await _capture_notices(bus)
    queue, persister, _ = _queue(bus=bus)
    sid = SessionId(uuid4())
    queue.enqueue_transcript(sid, _row(0))
    persister.fail = True
    await queue.flush_once()
    await _settle()
    persister.fail = False
    await queue.flush_once()
    persister.fail = True
    queue.enqueue_transcript(sid, _row(1))
    await queue.flush_once()
    await _settle()
    assert len(notices) == 2
