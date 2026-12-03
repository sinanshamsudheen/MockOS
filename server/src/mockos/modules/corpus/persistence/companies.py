"""Company profiles (``corpus.companies``). Returns domain models, never ORM rows."""

from __future__ import annotations

from collections.abc import Collection, Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from mockos.modules.corpus.domain.curated import CompanyData, CompanyProfileData
from mockos.modules.corpus.persistence.orm import CompanyRow
from mockos.shared.db import SessionFactory


def _to_domain(row: CompanyRow) -> CompanyData:
    return CompanyData(
        slug=row.slug,
        name=row.name,
        tracks=list(row.tracks),
        profile=CompanyProfileData.model_validate(row.profile),
    )


class SqlCompanyRepository:
    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def upsert_many(self, companies: Sequence[CompanyData]) -> None:
        if not companies:
            return
        rows = [
            {
                "slug": c.slug,
                "name": c.name,
                "tracks": list(c.tracks),
                "profile": c.profile.model_dump(mode="json"),
            }
            for c in companies
        ]
        stmt = insert(CompanyRow).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=[CompanyRow.slug],
            set_={
                "name": stmt.excluded.name,
                "tracks": stmt.excluded.tracks,
                "profile": stmt.excluded.profile,
            },
        )
        async with self._sessions() as s:
            await s.execute(stmt)
            await s.commit()

    async def get(self, slug: str) -> CompanyData | None:
        async with self._sessions() as s:
            row = await s.get(CompanyRow, slug)
            return None if row is None else _to_domain(row)

    async def list_all(self) -> list[CompanyData]:
        async with self._sessions() as s:
            rows = (await s.scalars(select(CompanyRow).order_by(CompanyRow.slug))).all()
            return [_to_domain(r) for r in rows]

    async def existing_slugs(self, slugs: Collection[str]) -> set[str]:
        if not slugs:
            return set()
        async with self._sessions() as s:
            found = await s.scalars(select(CompanyRow.slug).where(CompanyRow.slug.in_(slugs)))
            return set(found.all())

    async def slugs_sharing_tracks(self, tracks: Collection[str]) -> list[str]:
        if not tracks:
            return []
        async with self._sessions() as s:
            found = await s.scalars(
                select(CompanyRow.slug)
                .where(CompanyRow.tracks.overlap(list(tracks)))
                .order_by(CompanyRow.slug)
            )
            return list(found.all())
