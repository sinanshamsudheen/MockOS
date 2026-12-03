"""Bounded write-behind queue for the audio path (ARCHITECTURE.md §6).

Audio-path code enqueues synchronously. A single drain loop persists in order and retries
after ``retry_s`` on failure, so a Postgres outage never blocks or kills a session.

Overflow policy (when the buffer is at ``max_items``):
- checkpoints are coalesced to the newest per session and are droppable;
- non-terminal session writes are droppable;
- transcript rows and terminal session writes (ended/interrupted) are never dropped. If only
  protected items remain, the buffer grows past the bound and a warning is logged.
A dropped item marks its session ``history_incomplete``.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Literal, Protocol

from mockos.modules.evaluation.application.public import ThoughtRecord
from mockos.modules.interview.application.ports import (
    CheckpointRecord,
    CheckpointRepository,
    SessionRecord,
    SessionRepository,
    TranscriptRepository,
    TranscriptRow,
)
from mockos.shared.events import EventBus, NoticeRaised
from mockos.shared.types import SessionId, SessionStatus

logger = logging.getLogger(__name__)

TERMINAL = frozenset({SessionStatus.ENDED, SessionStatus.INTERRUPTED, SessionStatus.FAILED})


class WritePersister(Protocol):
    async def save_transcript(self, session_id: SessionId, rows: list[TranscriptRow]) -> None: ...

    async def save_checkpoint(self, record: CheckpointRecord) -> None: ...

    async def save_session(self, record: SessionRecord) -> None: ...

    async def save_thought(self, record: ThoughtRecord) -> None: ...


class ThoughtSink(Protocol):
    async def record_thought(self, record: ThoughtRecord) -> None: ...


class RepositoryPersister:
    def __init__(
        self,
        sessions: SessionRepository,
        checkpoints: CheckpointRepository,
        transcripts: TranscriptRepository,
        thoughts: ThoughtSink,
    ) -> None:
        self._sessions = sessions
        self._checkpoints = checkpoints
        self._transcripts = transcripts
        self._thoughts = thoughts

    async def save_transcript(self, session_id: SessionId, rows: list[TranscriptRow]) -> None:
        await self._transcripts.insert_many(session_id, rows)

    async def save_checkpoint(self, record: CheckpointRecord) -> None:
        await self._checkpoints.upsert_if_newer(record)

    async def save_session(self, record: SessionRecord) -> None:
        await self._sessions.update_lifecycle(record)

    async def save_thought(self, record: ThoughtRecord) -> None:
        await self._thoughts.record_thought(record)


@dataclass
class WriteOp:
    kind: Literal["transcript", "checkpoint", "session", "thought"]
    session_id: SessionId
    rows: list[TranscriptRow] = field(default_factory=list)
    checkpoint: CheckpointRecord | None = None
    session: SessionRecord | None = None
    thought: ThoughtRecord | None = None
    in_flight: bool = False

    @property
    def protected(self) -> bool:
        if self.kind == "transcript":
            return True
        return (
            self.kind == "session" and self.session is not None and self.session.status in TERMINAL
        )


class WriteBehindQueue:
    def __init__(
        self,
        *,
        persister: WritePersister,
        bus: EventBus,
        max_items: int,
        retry_s: float,
    ) -> None:
        self._persister = persister
        self._bus = bus
        self._max = max_items
        self._retry_s = retry_s
        self._ops: list[WriteOp] = []
        self._incomplete: set[SessionId] = set()
        self._notified: set[SessionId] = set()
        self._degraded = False
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self._stopped = False
        self._discarded: set[SessionId] = set()

    # --- introspection ---------------------------------------------------------------
    @property
    def pending(self) -> int:
        return len(self._ops)

    @property
    def degraded(self) -> bool:
        return self._degraded

    def incomplete(self, session_id: SessionId) -> bool:
        return session_id in self._incomplete

    def pending_for(self, session_id: SessionId, kind: str) -> list[WriteOp]:
        return [op for op in self._ops if op.session_id == session_id and op.kind == kind]

    # --- enqueue (synchronous, audio-path safe) ----------------------------------------
    def enqueue_transcript(self, session_id: SessionId, row: TranscriptRow) -> None:
        tail = self._ops[-1] if self._ops else None
        if (
            tail is not None
            and tail.kind == "transcript"
            and not tail.in_flight
            and (tail.session_id == session_id)
        ):
            tail.rows.append(row)  # coalesce consecutive rows into one batch
            return
        self._push(WriteOp(kind="transcript", session_id=session_id, rows=[row]))

    def enqueue_checkpoint(self, record: CheckpointRecord) -> None:
        self._ops = [
            op
            for op in self._ops
            if not (
                op.kind == "checkpoint" and op.session_id == record.session_id and not op.in_flight
            )
        ]
        self._push(WriteOp(kind="checkpoint", session_id=record.session_id, checkpoint=record))

    def discard_session(self, session_id: SessionId) -> None:
        """The session was deleted (account deletion): drop its queued writes for good.

        An in-flight write is kept (it is the head); its failure is then dropped instead of retried.
        """
        self._discarded.add(session_id)
        self._ops = [op for op in self._ops if op.session_id != session_id or op.in_flight]

    def discard_checkpoints(self, session_id: SessionId) -> None:
        self._ops = [
            op
            for op in self._ops
            if not (op.kind == "checkpoint" and op.session_id == session_id and not op.in_flight)
        ]

    def enqueue_session(self, record: SessionRecord) -> None:
        self._push(WriteOp(kind="session", session_id=record.id, session=record))

    def enqueue_thought(self, record: ThoughtRecord) -> None:
        self._push(WriteOp(kind="thought", session_id=record.session_id, thought=record))

    def _push(self, op: WriteOp) -> None:
        if len(self._ops) >= self._max and not self._evict_for(op):
            return
        self._ops.append(op)
        self._wake.set()

    def _evict_for(self, incoming: WriteOp) -> bool:
        """Make room for ``incoming``. False when the incoming droppable op must be dropped.

        Evaluator events (thoughts) go first, oldest first; then other droppable ops.
        """
        victims = [
            index
            for index, existing in enumerate(self._ops)
            if not existing.protected and not existing.in_flight
        ]
        thoughts = [i for i in victims if self._ops[i].kind == "thought"]
        for index in thoughts[:1] or victims[:1]:
            existing = self._ops.pop(index)
            self._incomplete.add(existing.session_id)
            return True
        if not incoming.protected:
            self._incomplete.add(incoming.session_id)
            logger.warning("write-behind buffer full of protected items; dropping incoming")
            return False
        logger.warning("write-behind buffer full of protected items; keeping %s", incoming.kind)
        return True

    # --- drain -------------------------------------------------------------------------
    async def flush_once(self) -> bool:
        """Persist queued ops in order. Returns True when the queue is empty.

        Serialized by a lock so the drain loop and an end/interrupt flush never persist the
        same head op twice.
        """
        async with self._lock:
            return await self._flush_locked()

    async def _flush_locked(self) -> bool:
        while self._ops:
            op = self._ops[0]
            if op.session_id in self._discarded:
                self._ops.pop(0)
                continue
            op.in_flight = True
            try:
                await self._save(op)
            except Exception:
                op.in_flight = False
                if op.session_id in self._discarded:
                    self._ops.pop(0)
                    continue
                self._on_failure(op)
                return False
            self._ops.pop(0)
            self._on_success()
        return True

    async def _save(self, op: WriteOp) -> None:
        if op.kind == "transcript":
            await self._persister.save_transcript(op.session_id, list(op.rows))
        elif op.kind == "checkpoint" and op.checkpoint is not None:
            await self._persister.save_checkpoint(op.checkpoint)
        elif op.kind == "session" and op.session is not None:
            await self._persister.save_session(op.session)
        elif op.kind == "thought" and op.thought is not None:
            await self._persister.save_thought(op.thought)

    def _on_failure(self, op: WriteOp) -> None:
        self._degraded = True
        if op.session_id not in self._notified:
            self._notified.add(op.session_id)
            self._bus.publish(
                NoticeRaised(
                    session_id=op.session_id,
                    level="warning",
                    code="db_degraded",
                    message="Saving is delayed; the interview continues.",
                )
            )

    def _on_success(self) -> None:
        if self._degraded:
            self._degraded = False
            self._notified.clear()

    async def run_forever(self) -> None:
        """Background drain loop. Start with ``fire_and_forget``; cancel on shutdown."""
        while not self._stopped:
            if not self._ops:
                self._wake.clear()
                await self._wake.wait()
                continue
            if not await self.flush_once():
                await asyncio.sleep(self._retry_s)

    def stop(self) -> None:
        self._stopped = True
        self._wake.set()
