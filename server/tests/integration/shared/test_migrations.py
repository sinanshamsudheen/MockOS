"""Baseline migration: RLS lockdown, enums, pgvector (DATABASE.md §2, §4)."""

from __future__ import annotations

from sqlalchemy import text

from mockos.shared.db import SessionFactory


async def test_every_table_has_rls_enabled(session_factory: SessionFactory) -> None:
    async with session_factory() as s:
        rows = (
            await s.execute(
                text(
                    "SELECT c.relname, c.relrowsecurity FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname IN ('app','corpus') AND c.relkind = 'r'"
                )
            )
        ).all()
    assert len(rows) >= 18
    assert all(r[1] for r in rows), [r[0] for r in rows if not r[1]]


async def test_data_api_roles_have_no_table_privileges(session_factory: SessionFactory) -> None:
    async with session_factory() as s:
        n = (
            await s.execute(
                text(
                    "SELECT count(*) FROM information_schema.role_table_grants "
                    "WHERE grantee IN ('anon','authenticated') "
                    "AND table_schema IN ('app','corpus')"
                )
            )
        ).scalar_one()
    assert n == 0


async def test_pgvector_extension_installed(session_factory: SessionFactory) -> None:
    async with session_factory() as s:
        ext = (
            await s.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector'"))
        ).scalar_one_or_none()
    assert ext == "vector"
