"""Community contributions and session-derived corpus rows. Domain models only."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, select, tuple_

from mockos.modules.corpus.domain.models import (
    AssessmentData,
    ContributionRecord,
    SessionDerivedDraft,
)
from mockos.modules.corpus.persistence.orm import ContributionRow, SessionDerivedRow
from mockos.shared.db import SessionFactory
from mockos.shared.types import ContributionStatus, UserId, new_id


def _to_domain(row: ContributionRow) -> ContributionRecord:
    return ContributionRecord(
        id=row.id,
        user_id=row.user_id,
        company_slug=row.company_slug,
        round_type=row.round_type,
        raw_text=row.raw_text,
        assessment=(
            AssessmentData.model_validate(row.assessment) if row.assessment is not None else None
        ),
        status=ContributionStatus(row.status),
        gift_code=row.gift_code,
        reviewed_by=row.reviewed_by,
        reviewed_at=row.reviewed_at,
        created_at=row.created_at,
    )


class SqlContributionRepository:
    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def create(
        self,
        user_id: UserId | None,
        company_slug: str | None,
        round_type: str | None,
        raw_text: str,
    ) -> ContributionRecord:
        async with self._sessions() as s:
            row = ContributionRow(
                id=new_id(),
                user_id=user_id,
                company_slug=company_slug,
                round_type=round_type,
                raw_text=raw_text,
                status=ContributionStatus.PENDING,
            )
            s.add(row)
            await s.commit()
            await s.refresh(row)
            return _to_domain(row)

    async def get(self, contribution_id: UUID) -> ContributionRecord | None:
        async with self._sessions() as s:
            row = await s.get(ContributionRow, contribution_id)
            return None if row is None else _to_domain(row)

    async def save(self, record: ContributionRecord) -> ContributionRecord:
        async with self._sessions() as s:
            row = await s.get(ContributionRow, record.id)
            if row is None:
                raise LookupError(f"contribution {record.id} not found")
            row.raw_text = record.raw_text
            row.company_slug = record.company_slug
            row.round_type = record.round_type
            row.assessment = (
                record.assessment.model_dump(mode="json") if record.assessment else None
            )
            row.status = record.status
            row.gift_code = record.gift_code
            row.reviewed_by = record.reviewed_by
            row.reviewed_at = record.reviewed_at
            await s.commit()
            await s.refresh(row)
            return _to_domain(row)

    async def list_for_user(
        self, user_id: UserId, cursor: tuple[datetime, UUID] | None, limit: int
    ) -> list[ContributionRecord]:
        stmt = select(ContributionRow).where(ContributionRow.user_id == user_id)
        return await self._page(stmt, cursor, limit)

    async def list_by_status(
        self, status: ContributionStatus, cursor: tuple[datetime, UUID] | None, limit: int
    ) -> list[ContributionRecord]:
        stmt = select(ContributionRow).where(ContributionRow.status == status)
        return await self._page(stmt, cursor, limit)

    async def _page(
        self,
        stmt: Select[ContributionRow],
        cursor: tuple[datetime, UUID] | None,
        limit: int,
    ) -> list[ContributionRecord]:
        if cursor is not None:
            stmt = stmt.where(
                tuple_(ContributionRow.created_at, ContributionRow.id) < tuple_(*cursor)
            )
        stmt = stmt.order_by(ContributionRow.created_at.desc(), ContributionRow.id.desc())
        async with self._sessions() as s:
            rows = (await s.scalars(stmt.limit(limit))).all()
            return [_to_domain(r) for r in rows]


class SqlSessionDerivedRepository:
    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def add(self, draft: SessionDerivedDraft) -> None:
        row = SessionDerivedRow(
            id=new_id(),
            source_ref=draft.source_ref,
            company_slug=draft.company_slug,
            branch=draft.branch,
            scrubbed_qa=[qa.model_dump(mode="json") for qa in draft.scrubbed_qa],
            verified=draft.verified,
        )
        async with self._sessions() as s:
            s.add(row)
            await s.commit()
