"""SQLAlchemy 2.0 async repositories for identity. They return domain models, never ORM rows."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from mockos.modules.identity.domain.gift import GiftCode
from mockos.modules.identity.domain.profile import Profile
from mockos.modules.identity.domain.resume import Resume
from mockos.modules.identity.persistence.orm import GiftCodeRow, ProfileRow, ResumeRow
from mockos.shared.db import SessionFactory
from mockos.shared.types import JobStatus, UserId


def _profile(row: ProfileRow) -> Profile:
    return Profile(
        user_id=UserId(row.user_id),
        full_name=row.full_name,
        branch=row.branch,
        college=row.college,
        graduation_year=row.graduation_year,
        target_companies=list(row.target_companies or []),
        placed_company=row.placed_company,
        is_admin=row.is_admin,
        corpus_consent=row.corpus_consent,
        corpus_consent_at=row.corpus_consent_at,
        access_until=row.access_until,
        adult_confirmed_at=row.adult_confirmed_at,
        last_seen_at=row.last_seen_at,
    )


def _resume(row: ResumeRow) -> Resume:
    return Resume(
        id=row.id,
        user_id=UserId(row.user_id),
        storage_path=row.storage_path,
        parsed=row.parsed,
        parse_status=row.parse_status,
        created_at=row.created_at,
    )


def _gift(row: GiftCodeRow) -> GiftCode:
    return GiftCode(
        code=row.code,
        issuer_id=UserId(row.issuer_id),
        contribution_id=row.contribution_id,
        days=row.days,
        redeemed_by=UserId(row.redeemed_by) if row.redeemed_by is not None else None,
        redeemed_at=row.redeemed_at,
        expires_at=row.expires_at,
    )


class SqlAlchemyProfileRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get(self, user_id: UserId) -> Profile | None:
        row = await self._s.get(ProfileRow, user_id)
        return None if row is None else _profile(row)

    async def save_onboarding(self, profile: Profile) -> None:
        onboarding: dict[str, Any] = {
            "full_name": profile.full_name,
            "branch": profile.branch,
            "college": profile.college,
            "graduation_year": profile.graduation_year,
            "target_companies": list(profile.target_companies),
            "placed_company": profile.placed_company,
            "adult_confirmed_at": profile.adult_confirmed_at,
        }
        stmt = pg_insert(ProfileRow).values(user_id=profile.user_id, **onboarding)
        stmt = stmt.on_conflict_do_update(
            index_elements=[ProfileRow.user_id],
            set_={**onboarding, "updated_at": func.now()},
        )
        await self._s.execute(stmt)

    async def set_consent(
        self, user_id: UserId, corpus_consent: bool, corpus_consent_at: datetime | None
    ) -> None:
        await self._s.execute(
            update(ProfileRow)
            .where(ProfileRow.user_id == user_id)
            .values(corpus_consent=corpus_consent, corpus_consent_at=corpus_consent_at)
        )

    async def set_access_until(self, user_id: UserId, access_until: datetime) -> None:
        await self._s.execute(
            update(ProfileRow)
            .where(ProfileRow.user_id == user_id)
            .values(access_until=access_until)
        )

    async def touch_last_seen(self, user_id: UserId, at: datetime) -> None:
        await self._s.execute(
            update(ProfileRow).where(ProfileRow.user_id == user_id).values(last_seen_at=at)
        )


class SqlAlchemyResumeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, resume: Resume) -> None:
        self._s.add(
            ResumeRow(
                id=resume.id,
                user_id=resume.user_id,
                storage_path=resume.storage_path,
                parsed=resume.parsed,
                parse_status=resume.parse_status,
                created_at=resume.created_at,
            )
        )
        await self._s.flush()

    async def latest_for_user(self, user_id: UserId) -> Resume | None:
        row = (
            await self._s.execute(
                select(ResumeRow)
                .where(ResumeRow.user_id == user_id)
                .order_by(ResumeRow.created_at.desc(), ResumeRow.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        return None if row is None else _resume(row)

    async def list_for_user(self, user_id: UserId) -> list[Resume]:
        rows = await self._s.scalars(select(ResumeRow).where(ResumeRow.user_id == user_id))
        return [_resume(r) for r in rows]

    async def set_parse_result(
        self, resume_id: UUID, status: JobStatus, parsed: dict[str, object] | None
    ) -> None:
        await self._s.execute(
            update(ResumeRow)
            .where(ResumeRow.id == resume_id)
            .values(parse_status=status, parsed=parsed)
        )

    async def delete_ids(self, resume_ids: list[UUID]) -> None:
        if resume_ids:
            await self._s.execute(delete(ResumeRow).where(ResumeRow.id.in_(resume_ids)))

    async def list_stale(self, cutoff: datetime) -> list[Resume]:
        # Inner join: a resume whose owner has no profile, or no last_seen_at, is never stale.
        stmt = (
            select(ResumeRow)
            .join(ProfileRow, ProfileRow.user_id == ResumeRow.user_id)
            .where(ProfileRow.last_seen_at < cutoff)
        )
        rows = await self._s.scalars(stmt)
        return [_resume(r) for r in rows]


class SqlAlchemyGiftCodeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, gift_code: GiftCode) -> None:
        self._s.add(
            GiftCodeRow(
                code=gift_code.code,
                issuer_id=gift_code.issuer_id,
                contribution_id=gift_code.contribution_id,
                days=gift_code.days,
                redeemed_by=None,
                redeemed_at=None,
                expires_at=gift_code.expires_at,
            )
        )
        await self._s.flush()

    async def get_for_update(self, code: str) -> GiftCode | None:
        row = (
            await self._s.execute(
                select(GiftCodeRow).where(GiftCodeRow.code == code).with_for_update()
            )
        ).scalar_one_or_none()
        return None if row is None else _gift(row)

    async def mark_redeemed(self, code: str, user_id: UserId, at: datetime) -> None:
        await self._s.execute(
            update(GiftCodeRow)
            .where(GiftCodeRow.code == code)
            .values(redeemed_by=user_id, redeemed_at=at)
        )


class SqlAlchemyIdentityUnitOfWork:
    """One session per unit of work. Exiting without ``commit()`` rolls back."""

    profiles: SqlAlchemyProfileRepository
    resumes: SqlAlchemyResumeRepository
    gift_codes: SqlAlchemyGiftCodeRepository

    def __init__(self, session_factory: SessionFactory) -> None:
        self._factory = session_factory
        self._session: AsyncSession | None = None

    async def __aenter__(self) -> SqlAlchemyIdentityUnitOfWork:
        session = self._factory()
        self._session = session
        self.profiles = SqlAlchemyProfileRepository(session)
        self.resumes = SqlAlchemyResumeRepository(session)
        self.gift_codes = SqlAlchemyGiftCodeRepository(session)
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        if self._session is not None:
            await self._session.close()

    async def commit(self) -> None:
        if self._session is None:
            raise RuntimeError("commit() outside the unit of work")
        await self._session.commit()
