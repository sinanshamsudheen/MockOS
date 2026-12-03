"""SQLAlchemy repositories for evaluation tables. Return domain models, never ORM rows."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from mockos.modules.evaluation.domain.models import ThoughtEntry, TurnScore
from mockos.modules.evaluation.domain.report import (
    AnnotatedTurn,
    MomentOfLoss,
    Radar,
    ReportMetrics,
    ReportNarrative,
    ReportRecord,
)
from mockos.modules.evaluation.persistence.orm import ReportRow, ThoughtEventRow, TurnScoreRow
from mockos.shared.db import SessionFactory
from mockos.shared.types import JobStatus, SessionId

_METRICS_KEY = "metrics"
_HISTORY_KEY = "history_incomplete"


class SqlTurnScoreStore:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._sessions = session_factory

    async def upsert(self, score: TurnScore) -> None:
        values: dict[str, Any] = {
            "session_id": score.session_id,
            "seq": score.seq,
            "quality": score.quality,
            "comfort": score.comfort,
            "technical": score.technical,
            "clarity": score.clarity,
            "completeness": score.completeness,
            "acoustic_confidence": score.acoustic_confidence,
            "color": score.color,
            "details": score.details,
        }
        stmt = insert(TurnScoreRow).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=["session_id", "seq"],
            set_={k: stmt.excluded[k] for k in values if k not in {"session_id", "seq"}},
        )
        async with self._sessions() as session:
            await session.execute(stmt)
            await session.commit()

    async def list_for_session(self, session_id: SessionId) -> list[TurnScore]:
        stmt = (
            select(TurnScoreRow)
            .where(TurnScoreRow.session_id == session_id)
            .order_by(TurnScoreRow.seq)
        )
        async with self._sessions() as session:
            rows = (await session.execute(stmt)).scalars().all()
        return [
            TurnScore(
                session_id=row.session_id,
                seq=row.seq,
                quality=row.quality,
                comfort=row.comfort,
                technical=row.technical,
                clarity=row.clarity,
                completeness=row.completeness,
                acoustic_confidence=row.acoustic_confidence,
                color=row.color,
                details=dict(row.details),
            )
            for row in rows
        ]


class SqlThoughtStore:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._sessions = session_factory

    async def add(self, entries: Sequence[ThoughtEntry]) -> None:
        if not entries:
            return
        rows = [
            ThoughtEventRow(
                session_id=e.session_id,
                t_ms=e.t_ms,
                agent=e.agent,
                kind=e.kind,
                payload={
                    "trigger": e.trigger,
                    "internal_reasoning": e.internal_reasoning,
                    "target_claim": e.target_claim,
                    "metrics": e.metrics,
                },
            )
            for e in entries
        ]
        async with self._sessions() as session:
            session.add_all(rows)
            await session.commit()

    async def list_for_session(self, session_id: SessionId) -> list[ThoughtEntry]:
        stmt = (
            select(ThoughtEventRow)
            .where(ThoughtEventRow.session_id == session_id)
            .order_by(ThoughtEventRow.t_ms, ThoughtEventRow.id)
        )
        async with self._sessions() as session:
            rows = (await session.execute(stmt)).scalars().all()
        return [
            ThoughtEntry.model_validate(
                {
                    "session_id": row.session_id,
                    "t_ms": row.t_ms,
                    "agent": row.agent,
                    "kind": row.kind,
                    **row.payload,
                }
            )
            for row in rows
        ]


def _to_record(row: ReportRow) -> ReportRecord:
    envelope: dict[str, Any] = dict(row.metrics or {})
    metrics_json = envelope.get(_METRICS_KEY)
    return ReportRecord(
        session_id=row.session_id,
        status=row.status,
        metrics=ReportMetrics.model_validate(metrics_json) if metrics_json else None,
        radar=Radar.model_validate(row.radar) if row.radar else None,
        moment_of_loss=MomentOfLoss.model_validate(row.moment_of_loss)
        if row.moment_of_loss
        else None,
        narrative=ReportNarrative.model_validate(row.narrative) if row.narrative else None,
        annotated_transcript=(
            [AnnotatedTurn.model_validate(t) for t in row.annotated_transcript]
            if row.annotated_transcript is not None
            else None
        ),
        history_incomplete=bool(envelope.get(_HISTORY_KEY, False)),
        share_token=row.share_token,
        shared_at=row.shared_at,
    )


class SqlReportStore:
    """``reports`` repository. ``history_incomplete`` is kept inside the ``metrics`` envelope."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._sessions = session_factory

    async def save_pending(self, session_id: SessionId) -> None:
        values: dict[str, Any] = {"session_id": session_id, "status": JobStatus.PENDING}
        stmt = insert(ReportRow).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=["session_id"],
            set_={
                "status": JobStatus.PENDING,
                "metrics": None,
                "radar": None,
                "moment_of_loss": None,
                "narrative": None,
                "annotated_transcript": None,
            },
        )
        async with self._sessions() as session:
            await session.execute(stmt)
            await session.commit()

    async def set_status(self, session_id: SessionId, status: JobStatus) -> None:
        stmt = update(ReportRow).where(ReportRow.session_id == session_id).values(status=status)
        async with self._sessions() as session:
            await session.execute(stmt)
            await session.commit()

    async def save_result(self, record: ReportRecord) -> None:
        envelope = {
            _METRICS_KEY: record.metrics.model_dump(mode="json") if record.metrics else None,
            _HISTORY_KEY: record.history_incomplete,
        }
        stmt = (
            update(ReportRow)
            .where(ReportRow.session_id == record.session_id)
            .values(
                status=record.status,
                metrics=envelope,
                radar=record.radar.model_dump(mode="json") if record.radar else None,
                moment_of_loss=(
                    record.moment_of_loss.model_dump(mode="json") if record.moment_of_loss else None
                ),
                narrative=(record.narrative.model_dump(mode="json") if record.narrative else None),
                annotated_transcript=(
                    [t.model_dump(mode="json") for t in record.annotated_transcript]
                    if record.annotated_transcript is not None
                    else None
                ),
            )
        )
        async with self._sessions() as session:
            await session.execute(stmt)
            await session.commit()

    async def get(self, session_id: SessionId) -> ReportRecord | None:
        stmt = select(ReportRow).where(ReportRow.session_id == session_id)
        async with self._sessions() as session:
            row = (await session.execute(stmt)).scalar_one_or_none()
        return _to_record(row) if row is not None else None

    async def get_by_share_token(self, token: str) -> ReportRecord | None:
        stmt = select(ReportRow).where(ReportRow.share_token == token)
        async with self._sessions() as session:
            row = (await session.execute(stmt)).scalar_one_or_none()
        return _to_record(row) if row is not None else None

    async def set_share(
        self, session_id: SessionId, token: str | None, shared_at: datetime | None
    ) -> None:
        stmt = (
            update(ReportRow)
            .where(ReportRow.session_id == session_id)
            .values(share_token=token, shared_at=shared_at)
        )
        async with self._sessions() as session:
            await session.execute(stmt)
            await session.commit()
