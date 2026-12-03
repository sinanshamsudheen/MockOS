"""Question bank with pgvector search (RAG.md §4) and question exposures.

Vector search always filters structured fields first, then orders by cosine distance with a
LIMIT (DATABASE.md §7). Returns domain models, never ORM rows.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, false, func, or_, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert

from mockos.modules.corpus.domain.models import (
    QuestionDraft,
    QuestionRecord,
    QuestionScope,
    RetrievalCriteria,
)
from mockos.modules.corpus.persistence.orm import QuestionExposureRow, QuestionRow
from mockos.shared.db import SessionFactory
from mockos.shared.types import Branch, Difficulty, SourceKind, new_id


def _to_domain(row: QuestionRow) -> QuestionRecord:
    return QuestionRecord(
        id=row.id,
        company_slug=row.company_slug,
        branch=Branch(row.branch) if row.branch is not None else None,
        round_type=row.round_type,
        topic=row.topic,
        difficulty=Difficulty(row.difficulty),
        prompt=row.prompt,
        reference_notes=row.reference_notes,
        source=SourceKind(row.source),
        verified=row.verified,
        year=row.year,
        frequency=row.frequency,
        created_at=row.created_at,
    )


def _values(draft: QuestionDraft, embedding: Sequence[float]) -> dict[str, object]:
    return {
        "company_slug": draft.company_slug,
        "branch": draft.branch,
        "round_type": draft.round_type,
        "topic": draft.topic,
        "difficulty": draft.difficulty,
        "prompt": draft.prompt,
        "reference_notes": draft.reference_notes,
        "source": draft.source,
        "verified": draft.verified,
        "year": draft.year,
        "embedding": list(embedding),
    }


def _scope_clause(scope: QuestionScope) -> ColumnElement[bool]:
    parts: list[ColumnElement[bool]] = []
    if scope.company_slugs:
        parts.append(QuestionRow.company_slug.in_(scope.company_slugs))
    if scope.include_generic:
        parts.append(QuestionRow.company_slug.is_(None))
    return or_(*parts) if parts else false()


def _filters(criteria: RetrievalCriteria) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = [
        QuestionRow.round_type == criteria.round_type,
        QuestionRow.difficulty.in_(list(criteria.difficulties)),
    ]
    if criteria.scope is not None:
        clauses.append(_scope_clause(criteria.scope))
    if criteria.branch is not None:
        clauses.append(or_(QuestionRow.branch == criteria.branch, QuestionRow.branch.is_(None)))
    if criteria.exclude_ids:
        clauses.append(QuestionRow.id.not_in(list(criteria.exclude_ids)))
    if criteria.not_asked_by is not None and criteria.asked_since is not None:
        asked = select(QuestionExposureRow.question_id).where(
            QuestionExposureRow.user_id == criteria.not_asked_by,
            QuestionExposureRow.asked_at >= criteria.asked_since,
        )
        clauses.append(QuestionRow.id.not_in(asked))
    return clauses


class SqlQuestionRepository:
    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def add(self, draft: QuestionDraft, embedding: Sequence[float]) -> QuestionRecord:
        async with self._sessions() as s:
            row = QuestionRow(id=new_id(), **_values(draft, embedding))
            s.add(row)
            await s.commit()
            await s.refresh(row)
            return _to_domain(row)

    async def get(self, question_id: UUID) -> QuestionRecord | None:
        async with self._sessions() as s:
            row = await s.get(QuestionRow, question_id)
            return None if row is None else _to_domain(row)

    async def update(
        self, question_id: UUID, draft: QuestionDraft, embedding: Sequence[float] | None
    ) -> QuestionRecord | None:
        async with self._sessions() as s:
            row = await s.get(QuestionRow, question_id)
            if row is None:
                return None
            values = _values(draft, embedding if embedding is not None else row.embedding)
            for key, value in values.items():
                setattr(row, key, value)
            await s.commit()
            await s.refresh(row)
            return _to_domain(row)

    async def delete(self, question_id: UUID) -> bool:
        async with self._sessions() as s:
            row = await s.get(QuestionRow, question_id)
            if row is None:
                return False
            await s.delete(row)
            await s.commit()
            return True

    async def nearest(
        self, company_slug: str | None, round_type: str, embedding: Sequence[float]
    ) -> tuple[QuestionRecord, float] | None:
        distance = QuestionRow.embedding.cosine_distance(list(embedding)).label("distance")
        stmt = (
            select(QuestionRow, distance)
            .where(
                QuestionRow.company_slug.is_not_distinct_from(company_slug),
                QuestionRow.round_type == round_type,
            )
            .order_by(distance)
            .limit(1)
        )
        async with self._sessions() as s:
            result = (await s.execute(stmt)).first()
        if result is None:
            return None
        row, dist = result
        return _to_domain(row), 1.0 - float(dist)

    async def bump_frequency(self, question_id: UUID) -> None:
        async with self._sessions() as s:
            await s.execute(
                update(QuestionRow)
                .where(QuestionRow.id == question_id)
                .values(frequency=QuestionRow.frequency + 1)
            )
            await s.commit()

    async def count_in_scope(self, scope: QuestionScope, round_type: str) -> int:
        stmt = select(func.count()).select_from(QuestionRow).where(
            QuestionRow.round_type == round_type, _scope_clause(scope)
        )  # fmt: skip
        async with self._sessions() as s:
            return int(await s.scalar(stmt) or 0)

    async def search(self, criteria: RetrievalCriteria) -> list[QuestionRecord]:
        stmt = select(QuestionRow).where(and_(*_filters(criteria)))
        if criteria.hint_vector is not None:
            stmt = stmt.order_by(QuestionRow.embedding.cosine_distance(list(criteria.hint_vector)))
        else:
            stmt = stmt.order_by(
                QuestionRow.verified.desc(), QuestionRow.frequency.desc(), func.random()
            )
        stmt = stmt.limit(criteria.limit)
        async with self._sessions() as s:
            rows = (await s.scalars(stmt)).all()
            return [_to_domain(r) for r in rows]

    async def list_page(
        self,
        company_slug: str | None,
        round_type: str | None,
        cursor: tuple[datetime, UUID] | None,
        limit: int,
    ) -> list[QuestionRecord]:
        stmt = select(QuestionRow)
        if company_slug is not None:
            stmt = stmt.where(QuestionRow.company_slug == company_slug)
        if round_type is not None:
            stmt = stmt.where(QuestionRow.round_type == round_type)
        if cursor is not None:
            stmt = stmt.where(
                tuple_(QuestionRow.created_at, QuestionRow.id) < tuple_(cursor[0], cursor[1])
            )
        stmt = stmt.order_by(QuestionRow.created_at.desc(), QuestionRow.id.desc()).limit(limit)
        async with self._sessions() as s:
            rows = (await s.scalars(stmt)).all()
            return [_to_domain(r) for r in rows]

    async def mark_asked(self, user_id: UUID, question_ids: Sequence[UUID]) -> None:
        if not question_ids:
            return
        rows = [{"user_id": user_id, "question_id": qid} for qid in dict.fromkeys(question_ids)]
        stmt = insert(QuestionExposureRow).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=[QuestionExposureRow.user_id, QuestionExposureRow.question_id],
            set_={"asked_at": func.now()},
        )
        async with self._sessions() as s:
            await s.execute(stmt)
            await s.commit()
