"""SQLAlchemy 2.0 async repositories for sessions, checkpoints and transcript segments.

They implement the ports in ``application/ports.py`` and return domain DTOs, never ORM rows.
Each call opens and commits its own short transaction (write-behind calls run in background).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import CursorResult

from mockos.modules.interview.application.ports import (
    CheckpointRecord,
    SessionRecord,
    TranscriptRow,
)
from mockos.modules.interview.persistence.orm import (
    InterviewSessionRow,
    SessionCheckpointRow,
    TranscriptSegmentRow,
)
from mockos.shared.db import SessionFactory
from mockos.shared.types import (
    Branch,
    FocusTopic,
    InterviewMode,
    SessionId,
    SessionStatus,
    UserId,
)


def _to_session(row: InterviewSessionRow) -> SessionRecord:
    return SessionRecord(
        id=SessionId(row.id),
        user_id=UserId(row.user_id),
        mode=InterviewMode(row.mode),
        focus_topic=FocusTopic(row.focus_topic) if row.focus_topic else None,
        company_slug=row.company_slug,
        branch=Branch(row.branch),
        status=SessionStatus(row.status),
        config=dict(row.config),
        started_at=row.started_at,
        ended_at=row.ended_at,
        duration_ms=row.duration_ms,
        latency_stats=dict(row.latency_stats) if row.latency_stats is not None else None,
        corpus_eligible=row.corpus_eligible,
        created_at=row.created_at,
    )


def _to_checkpoint(row: SessionCheckpointRow) -> CheckpointRecord:
    return CheckpointRecord(
        session_id=SessionId(row.session_id),
        version=row.version,
        state=dict(row.state),
        updated_at=row.updated_at,
    )


def _to_transcript(row: TranscriptSegmentRow) -> TranscriptRow:
    return TranscriptRow(
        seq=row.seq,
        speaker=row.speaker,
        text=row.text,
        start_ms=row.start_ms,
        end_ms=row.end_ms,
        interrupted=row.interrupted,
        phase=row.phase,
        words=row.words,
    )


class SqlSessionRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._sf = session_factory

    async def insert(self, record: SessionRecord) -> None:
        async with self._sf() as session:
            session.add(
                InterviewSessionRow(
                    id=record.id,
                    user_id=record.user_id,
                    mode=record.mode,
                    focus_topic=record.focus_topic.value if record.focus_topic else None,
                    company_slug=record.company_slug,
                    branch=record.branch,
                    status=record.status,
                    config=dict(record.config),
                    started_at=record.started_at,
                    ended_at=record.ended_at,
                    duration_ms=record.duration_ms,
                    latency_stats=record.latency_stats,
                    corpus_eligible=record.corpus_eligible,
                    created_at=record.created_at,
                )
            )
            await session.commit()

    async def get(self, session_id: SessionId) -> SessionRecord | None:
        async with self._sf() as session:
            row = await session.get(InterviewSessionRow, session_id)
            return _to_session(row) if row is not None else None

    async def list_page(
        self, user_id: UserId, limit: int, after: tuple[datetime, UUID] | None
    ) -> list[SessionRecord]:
        stmt = (
            select(InterviewSessionRow)
            .where(InterviewSessionRow.user_id == user_id)
            .order_by(InterviewSessionRow.created_at.desc(), InterviewSessionRow.id.desc())
            .limit(limit)
        )
        if after is not None:
            created, sid = after
            stmt = stmt.where(
                tuple_(InterviewSessionRow.created_at, InterviewSessionRow.id)
                < tuple_(created, sid)
            )
        async with self._sf() as session:
            rows = (await session.execute(stmt)).scalars().all()
            return [_to_session(r) for r in rows]

    async def count_created_since(self, user_id: UserId, since: datetime) -> int:
        stmt = select(func.count()).where(
            InterviewSessionRow.user_id == user_id,
            InterviewSessionRow.created_at >= since,
        )
        async with self._sf() as session:
            return int((await session.execute(stmt)).scalar_one())

    async def update_lifecycle(self, record: SessionRecord) -> None:
        values: dict[str, Any] = {
            "status": record.status,
            "started_at": record.started_at,
            "ended_at": record.ended_at,
            "duration_ms": record.duration_ms,
            "latency_stats": record.latency_stats,
        }
        async with self._sf() as session:
            await session.execute(
                update(InterviewSessionRow)
                .where(InterviewSessionRow.id == record.id)
                .values(**values)
            )
            await session.commit()

    async def delete(self, session_id: SessionId) -> None:
        async with self._sf() as session:
            await session.execute(
                delete(InterviewSessionRow).where(InterviewSessionRow.id == session_id)
            )
            await session.commit()

    async def mark_stale_active_interrupted(self) -> int:
        async with self._sf() as session:
            result = cast(
                CursorResult[Any],
                await session.execute(
                    update(InterviewSessionRow)
                    .where(InterviewSessionRow.status == SessionStatus.ACTIVE)
                    .values(status=SessionStatus.INTERRUPTED)
                ),
            )
            await session.commit()
            return int(result.rowcount or 0)

    async def list_recent(self, limit: int) -> list[SessionRecord]:
        stmt = (
            select(InterviewSessionRow)
            .where(InterviewSessionRow.latency_stats.is_not(None))
            .order_by(InterviewSessionRow.created_at.desc(), InterviewSessionRow.id.desc())
            .limit(limit)
        )
        async with self._sf() as session:
            rows = (await session.execute(stmt)).scalars().all()
            return [_to_session(r) for r in rows]


class SqlCheckpointRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._sf = session_factory

    async def upsert_if_newer(self, record: CheckpointRecord) -> None:
        stmt = pg_insert(SessionCheckpointRow).values(
            session_id=record.session_id,
            version=record.version,
            state=record.state,
            updated_at=record.updated_at,
        )
        # ">=": the final checkpoint at end/interrupt repeats the last turn's version.
        stmt = stmt.on_conflict_do_update(
            index_elements=[SessionCheckpointRow.session_id],
            set_={
                "version": stmt.excluded.version,
                "state": stmt.excluded.state,
                "updated_at": stmt.excluded.updated_at,
            },
            where=SessionCheckpointRow.version <= stmt.excluded.version,
        )
        async with self._sf() as session:
            await session.execute(stmt)
            await session.commit()

    async def get(self, session_id: SessionId) -> CheckpointRecord | None:
        async with self._sf() as session:
            row = await session.get(SessionCheckpointRow, session_id)
            return _to_checkpoint(row) if row is not None else None

    async def delete_for_sessions_ended_before(self, cutoff: datetime) -> int:
        ended = select(InterviewSessionRow.id).where(InterviewSessionRow.ended_at < cutoff)
        async with self._sf() as session:
            result = cast(
                CursorResult[Any],
                await session.execute(
                    delete(SessionCheckpointRow).where(SessionCheckpointRow.session_id.in_(ended))
                ),
            )
            await session.commit()
            return int(result.rowcount or 0)


class SqlTranscriptRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._sf = session_factory

    async def insert_many(self, session_id: SessionId, rows: list[TranscriptRow]) -> None:
        if not rows:
            return
        values = [
            {
                "session_id": session_id,
                "seq": r.seq,
                "speaker": r.speaker,
                "text": r.text,
                "start_ms": r.start_ms,
                "end_ms": r.end_ms,
                "interrupted": r.interrupted,
                "words": r.words,
                "phase": r.phase,
            }
            for r in rows
        ]
        stmt = pg_insert(TranscriptSegmentRow).values(values)
        stmt = stmt.on_conflict_do_nothing(index_elements=["session_id", "seq"])
        async with self._sf() as session:
            await session.execute(stmt)
            await session.commit()

    async def list_for_session(self, session_id: SessionId) -> list[TranscriptRow]:
        stmt = (
            select(TranscriptSegmentRow)
            .where(TranscriptSegmentRow.session_id == session_id)
            .order_by(TranscriptSegmentRow.seq)
        )
        async with self._sf() as session:
            rows = (await session.execute(stmt)).scalars().all()
            return [_to_transcript(r) for r in rows]
