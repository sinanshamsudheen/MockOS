"""Composition root: the real container wires every module against Postgres and a full
HTTP journey works end-to-end with no third-party keys (NFR-REL-1, NFR-SEC-1)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr

from mockos.bootstrap import Container, build_container
from mockos.main import create_app
from mockos.modules.agents.application.public import AgentsFacade
from mockos.modules.code_exec.application.public import CodeExecFacade
from mockos.modules.corpus.application.public import CorpusFacade
from mockos.modules.evaluation.application.public import EvaluationFacade
from mockos.modules.identity.application.public import IdentityFacade
from mockos.modules.interview.application.public import InterviewFacade, TranscriptAppend
from mockos.modules.voice.application.public import VoiceFacade
from mockos.shared.auth import AdminChecker, AuthenticatedUser, TokenVerifier
from mockos.shared.config import Settings
from mockos.shared.db import SessionFactory
from mockos.shared.tasks import supervisor
from mockos.shared.types import SessionId, Speaker, UserId


class FakeTokenVerifier:
    """Accepts ``test:<uuid>`` (same scheme as ``tests/conftest.py``)."""

    async def verify(self, token: str) -> AuthenticatedUser:
        return AuthenticatedUser(user_id=UserId(UUID(token.removeprefix("test:"))))


FACADES = (
    AgentsFacade,
    CodeExecFacade,
    CorpusFacade,
    EvaluationFacade,
    IdentityFacade,
    InterviewFacade,
    VoiceFacade,
    AdminChecker,
)


@pytest.fixture
async def container(pg_url: str, clean_db: SessionFactory) -> AsyncIterator[Container]:
    settings = Settings(  # type: ignore[call-arg]
        APP_ENV="test",
        DATABASE_URL=SecretStr(pg_url),
        TURN_SHARED_SECRET=SecretStr("turn-test-secret"),
        PISTON_URL="http://127.0.0.1:9",
        _env_file=None,
    )
    c = await build_container(settings)
    c.registry.register(TokenVerifier, FakeTokenVerifier())  # type: ignore[type-abstract]
    try:
        yield c
    finally:
        await c.aclose()


async def test_every_facade_is_registered(container: Container) -> None:
    for key in FACADES:
        assert container.registry.maybe(key) is not None, key.__name__


async def test_full_journey_over_http(
    container: Container,
    make_user: Callable[[], Awaitable[UserId]],
    auth_headers: Callable[[UUID], dict[str, str]],
) -> None:
    """FR-ACC-2, FR-MODE-1, NFR-CAP-1: onboard → create session → end → report pending/ready."""
    user = await make_user()
    headers = auth_headers(user)
    app = create_app(container.settings, container=container)
    await container.startup()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t/api/v1") as client:
        r = await client.put(
            "/me/profile",
            headers=headers,
            json={"full_name": "Asha Rao", "branch": "cs", "confirm_adult": True},
        )
        assert r.status_code == 200, r.text
        assert r.json()["onboarding_complete"] is True

        modes = await client.get("/modes")
        assert modes.status_code == 200
        assert {m["mode"] for m in modes.json()["modes"]} >= {"full_panel", "blitz", "focus"}

        langs = await client.get("/languages")  # Piston unreachable -> static fallback
        assert langs.status_code == 200
        assert len(langs.json()["languages"]) == 6

        created = await client.post(
            "/sessions", headers=headers, json={"mode": "full_panel", "branch": "cs"}
        )
        assert created.status_code == 201, created.text
        body = created.json()
        sid = body["session_id"]
        urls = [u for s in body["ice_servers"] for u in s["urls"]]
        assert any(u.startswith("turn:") for u in urls)

        detail = await client.get(f"/sessions/{sid}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["status"] == "created"

        # Voice calls attach_pipeline on the WebRTC offer; simulate that (no real WebRTC here).
        interview = container.registry.get(InterviewFacade)  # type: ignore[type-abstract]
        live = await interview.attach_pipeline(SessionId(UUID(sid)), user)
        assert live.session_id == UUID(sid)
        seq = interview.append_transcript(
            live.session_id,
            TranscriptAppend(
                speaker=Speaker.HR, text="Tell me about yourself.", start_ms=0, end_ms=900
            ),
        )
        assert seq >= 0

        ended = await client.post(f"/sessions/{sid}/end", headers=headers)
        assert ended.status_code == 200, ended.text
        await supervisor().drain(grace_s=10)

        report = await client.get(f"/reports/{sid}", headers=headers)
        assert report.status_code == 200, report.text
        assert report.json()["status"] in ("pending", "running", "ready", "failed")

        other = auth_headers(await make_user())
        assert (await client.get(f"/sessions/{sid}", headers=other)).status_code == 404
        assert (await client.get(f"/reports/{sid}", headers=other)).status_code == 404


async def test_seed_problems_loaded_on_startup(container: Container) -> None:
    await container.startup()
    assert container.session_factory is not None
    from sqlalchemy import text

    async with container.session_factory() as s:
        n = (await s.execute(text("SELECT count(*) FROM app.coding_problems"))).scalar_one()
    assert n >= 3


async def test_capacity_limit_returns_503_with_retry_after(
    container: Container,
    make_user: Callable[[], Awaitable[UserId]],
    auth_headers: Callable[[UUID], dict[str, str]],
) -> None:
    """NFR-CAP-1: with MAX_CONCURRENT_SESSIONS=2 live sessions, a third user's
    ``POST /sessions`` is rejected with 503 ``capacity_full`` and ``Retry-After``; ending a
    session frees the slot."""
    assert container.settings.MAX_CONCURRENT_SESSIONS == 2
    app = create_app(container.settings, container=container)
    await container.startup()
    interview = container.registry.get(InterviewFacade)  # type: ignore[type-abstract]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t/api/v1") as client:
        live: list[tuple[UserId, str]] = []
        for _ in range(3):
            user = await make_user()
            r = await client.put(
                "/me/profile",
                headers=auth_headers(user),
                json={"full_name": "Cap Test", "branch": "cs", "confirm_adult": True},
            )
            assert r.status_code == 200, r.text
            live.append((user, ""))
        for i in range(2):
            user = live[i][0]
            created = await client.post(
                "/sessions", headers=auth_headers(user), json={"mode": "blitz", "branch": "cs"}
            )
            assert created.status_code == 201, created.text
            sid = created.json()["session_id"]
            await interview.attach_pipeline(SessionId(UUID(sid)), user)
            live[i] = (user, sid)
        assert await interview.active_session_count() == 2

        third = live[2][0]
        full = await client.post(
            "/sessions", headers=auth_headers(third), json={"mode": "blitz", "branch": "cs"}
        )
        assert full.status_code == 503, full.text
        assert full.json()["code"] == "capacity_full"
        assert int(full.headers["Retry-After"]) == container.settings.CAPACITY_RETRY_AFTER_S

        ended = await client.post(f"/sessions/{live[0][1]}/end", headers=auth_headers(live[0][0]))
        assert ended.status_code == 200, ended.text
        freed = await client.post(
            "/sessions", headers=auth_headers(third), json={"mode": "blitz", "branch": "cs"}
        )
        assert freed.status_code == 201, freed.text
