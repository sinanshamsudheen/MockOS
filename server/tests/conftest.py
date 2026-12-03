"""Shared pytest fixtures.

* ``pg_url``: a session-scoped ``pgvector/pgvector`` Testcontainer migrated to ``head``.
* ``session_factory`` / ``clean_db``: async SQLAlchemy access with per-test truncation.
* ``make_user``: inserts a row into the (stub) ``auth.users`` table.
* ``FakeTokenVerifier`` / ``auth_headers``: bearer tokens of the form ``test:<uuid>``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from mockos.shared.auth import AuthenticatedUser
from mockos.shared.config import Settings
from mockos.shared.db import SessionFactory, create_engine, create_session_factory
from mockos.shared.errors import UnauthorizedError
from mockos.shared.types import UserId, new_id

SERVER_ROOT = Path(__file__).resolve().parents[1]
PGVECTOR_IMAGE = "pgvector/pgvector:pg17"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        path = str(item.path)
        if "/tests/unit/" in path:
            item.add_marker(pytest.mark.unit)
        elif "/tests/integration/" in path:
            item.add_marker(pytest.mark.integration)


def alembic_config(url: str) -> Config:
    cfg = Config(str(SERVER_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVER_ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


@pytest.fixture
def settings() -> Settings:
    return Settings(APP_ENV="test", _env_file=None)  # type: ignore[call-arg]


@pytest.fixture(scope="session")
def pg_url() -> Iterator[str]:
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer(PGVECTOR_IMAGE, driver=None) as pg:
        url = pg.get_connection_url().replace("postgresql://", "postgresql+asyncpg://", 1)
        command.upgrade(alembic_config(url), "head")
        yield url


@pytest.fixture
async def session_factory(pg_url: str) -> AsyncIterator[SessionFactory]:
    engine = create_engine(pg_url, pool_size=2, max_overflow=2)
    try:
        yield create_session_factory(engine)
    finally:
        await engine.dispose()


@pytest.fixture
async def clean_db(session_factory: SessionFactory) -> SessionFactory:
    """Truncate every app/corpus table and the auth stub before the test."""
    async with session_factory() as s:
        rows = await s.execute(
            text("SELECT schemaname, tablename FROM pg_tables WHERE schemaname IN ('app','corpus')")
        )
        tables = [f'{r[0]}."{r[1]}"' for r in rows]
        tables.append("auth.users")
        await s.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
        await s.commit()
    return session_factory


@pytest.fixture
def make_user(clean_db: SessionFactory) -> Callable[[], Awaitable[UserId]]:
    async def _make() -> UserId:
        uid = UserId(new_id())
        async with clean_db() as s:
            await s.execute(text("INSERT INTO auth.users (id) VALUES (:id)"), {"id": uid})
            await s.commit()
        return uid

    return _make


class FakeTokenVerifier:
    """Accepts ``test:<uuid>`` bearer tokens. Never use outside tests."""

    async def verify(self, token: str) -> AuthenticatedUser:
        prefix, _, raw = token.partition(":")
        if prefix != "test":
            raise UnauthorizedError("invalid token")
        try:
            return AuthenticatedUser(user_id=UserId(UUID(raw)), email=f"{raw[:8]}@example.test")
        except ValueError as exc:
            raise UnauthorizedError("invalid token") from exc


def auth_headers(user_id: UUID) -> dict[str, str]:
    return {"Authorization": f"Bearer test:{user_id}"}
