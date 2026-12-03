"""Interview HTTP routes: contract status codes, ownership 404s, limits and admin endpoints."""

import asyncio
from uuid import UUID

from mockos.modules.interview.api import router as interview_router
from mockos.modules.interview.application.public import TranscriptAppend
from mockos.modules.interview.application.services import InterviewService
from mockos.shared.config import Settings
from mockos.shared.ratelimit import limiter
from mockos.shared.types import EndReason, SessionId, Speaker, UserId

from .conftest import InterviewEnv, integration_config


async def _create(client, headers, body: dict | None = None):  # type: ignore[no-untyped-def]
    payload = body or {"mode": "focus", "branch": "cs", "focus_topic": "dsa"}
    return await client.post("/sessions", json=payload, headers=headers)


async def test_modes_is_public_and_lists_companies(
    interview_env: InterviewEnv, api_client_factory
) -> None:  # type: ignore[no-untyped-def]
    """FR-MODE-1..5: GET /modes is public and lists modes, companies and branches."""
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        r = await client.get("/modes")
    assert r.status_code == 200
    body = r.json()
    labels = {m["mode"]: m["label"] for m in body["modes"]}
    assert labels["full_panel"] == "Full Panel"
    assert body["companies"][0]["slug"] == "acme"
    assert "cs" in body["branches"]


async def test_create_session_returns_201_with_ice_servers(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    """FR-MODE-2: creating a focus session returns 201, ICE servers and an expiry."""
    user = await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        r = await _create(client, auth_headers(user))
    assert r.status_code == 201
    body = r.json()
    assert body["ice_servers"][0]["urls"] == ["stun:turn.test:3478"]
    assert "expires_at" in body


async def test_create_requires_auth(interview_env: InterviewEnv, api_client_factory) -> None:  # type: ignore[no-untyped-def]
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        r = await _create(client, {})
    assert r.status_code == 401


async def test_create_without_profile_is_403(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    user = await make_user()
    interview_env.identity.has_profile = False
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        r = await _create(client, auth_headers(user))
    assert r.status_code == 403
    assert r.json()["code"] == "profile_required"


async def test_create_with_expired_access_is_403(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    user = await make_user()
    interview_env.identity.has_access = False
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        r = await _create(client, auth_headers(user))
    assert r.status_code == 403
    assert r.json()["code"] == "access_expired"


async def test_company_mode_without_company_is_422(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    user = await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        r = await _create(client, auth_headers(user), {"mode": "company", "branch": "cs"})
    assert r.status_code == 422


async def test_daily_limit_returns_429(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    """SECURITY §3: SESSIONS_PER_USER_PER_DAY=3 then 429 daily_limit_reached."""
    user = await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        for _ in range(3):
            assert (await _create(client, auth_headers(user))).status_code == 201
        r = await _create(client, auth_headers(user))
    assert r.status_code == 429
    assert r.json()["code"] == "daily_limit_reached"


async def test_maintenance_mode_returns_503(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    user = await make_user()
    interview_env.config = integration_config(maintenance_mode=True)
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        r = await _create(client, auth_headers(user))
    assert r.status_code == 503
    assert r.json()["code"] == "maintenance"


async def test_second_live_session_returns_409(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    """409 session_already_active when the user already has a live session."""
    user = await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        created = await _create(client, auth_headers(user))
        await service.attach_pipeline(SessionId(UUID(created.json()["session_id"])), UserId(user))
        r = await _create(client, auth_headers(user))
    assert r.status_code == 409
    assert r.json()["code"] == "session_already_active"


async def test_list_sessions_is_own_and_paginated(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    user, other = await make_user(), await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        for _ in range(3):
            await _create(client, auth_headers(user))
        await _create(client, auth_headers(other))
        first = await client.get("/sessions?limit=2", headers=auth_headers(user))
        assert first.status_code == 200
        page = first.json()
        assert len(page["items"]) == 2
        assert page["next_cursor"] is not None
        second = await client.get(
            f"/sessions?limit=2&cursor={page['next_cursor']}", headers=auth_headers(user)
        )
    ids = [i["id"] for i in page["items"]] + [i["id"] for i in second.json()["items"]]
    assert len(set(ids)) == 3
    assert second.json()["next_cursor"] is None


async def test_ownership_returns_404_for_other_users_session(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    """Ownership: user B gets 404 for user A's session on every owned endpoint."""
    owner, intruder = await make_user(), await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        created = await _create(client, auth_headers(owner))
        sid = created.json()["session_id"]
        h = auth_headers(intruder)
        results = {
            "get": (await client.get(f"/sessions/{sid}", headers=h)).status_code,
            "end": (await client.post(f"/sessions/{sid}/end", headers=h)).status_code,
            "resume": (await client.post(f"/sessions/{sid}/resume", headers=h)).status_code,
            "transcript": (await client.get(f"/sessions/{sid}/transcript", headers=h)).status_code,
            "delete": (await client.delete(f"/sessions/{sid}", headers=h)).status_code,
        }
        still_there = (
            await client.get(f"/sessions/{sid}", headers=auth_headers(owner))
        ).status_code
    assert results == {"get": 404, "end": 404, "resume": 404, "transcript": 404, "delete": 404}
    assert still_there == 200


async def test_get_session_detail_for_owner(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    user = await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        created = await _create(client, auth_headers(user))
        r = await client.get(
            f"/sessions/{created.json()['session_id']}", headers=auth_headers(user)
        )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "created"
    assert body["can_resume"] is False
    assert body["phase"] is None


async def test_end_of_created_session_is_409(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    user = await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        created = await _create(client, auth_headers(user))
        r = await client.post(
            f"/sessions/{created.json()['session_id']}/end", headers=auth_headers(user)
        )
    assert r.status_code == 409


async def test_transcript_is_409_while_session_is_not_finished(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    """Transcript is post-session only: a created session returns 409."""
    user = await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        created = await _create(client, auth_headers(user))
        r = await client.get(
            f"/sessions/{created.json()['session_id']}/transcript", headers=auth_headers(user)
        )
    assert r.status_code == 409


async def test_full_lifecycle_end_then_transcript_then_delete(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    """Create -> attach (voice) -> speak -> end -> transcript -> delete."""
    user = await make_user()
    service: InterviewService = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        created = await _create(client, auth_headers(user))
        sid = UUID(created.json()["session_id"])
        await service.attach_pipeline(SessionId(sid), UserId(user))
        service.append_transcript(
            SessionId(sid),
            TranscriptAppend(speaker=Speaker.CANDIDATE, text="A trie.", start_ms=0, end_ms=900),
        )
        await service.end_session(SessionId(sid), EndReason.USER)
        detail = await client.get(f"/sessions/{sid}", headers=auth_headers(user))
        transcript = await client.get(f"/sessions/{sid}/transcript", headers=auth_headers(user))
        deleted = await client.delete(f"/sessions/{sid}", headers=auth_headers(user))
        gone = await client.get(f"/sessions/{sid}", headers=auth_headers(user))
    assert detail.json()["status"] == "ended"
    assert detail.json()["duration_ms"] is not None
    assert [s["text"] for s in transcript.json()["segments"]] == ["A trie."]
    assert deleted.status_code == 204
    assert gone.status_code == 404


async def test_resume_interrupted_session_over_http(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    """NFR-REL-1: no reconnect marks the session interrupted; resume returns 200."""
    user = await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        created = await _create(client, auth_headers(user))
        sid = UUID(created.json()["session_id"])
        await service.attach_pipeline(SessionId(sid), UserId(user))
        service.append_transcript(
            SessionId(sid),
            TranscriptAppend(speaker=Speaker.CANDIDATE, text="x", start_ms=0, end_ms=1500),
        )
        await service.on_transport_disconnected(SessionId(sid))
        detail = None
        for _ in range(200):  # the interrupt write is real I/O; poll until it lands
            await asyncio.sleep(0.01)
            detail = await client.get(f"/sessions/{sid}", headers=auth_headers(user))
            if detail.json()["status"] == "interrupted":
                break
        resumed = await client.post(f"/sessions/{sid}/resume", headers=auth_headers(user))
    assert detail.json()["status"] == "interrupted"
    assert resumed.status_code == 200
    assert resumed.json()["resumed_from_ms"] == 1500


async def test_admin_endpoints_require_admin(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    """NFR-CAP-1 / FR-ADM-1: active-count and latency are admin only."""
    user = await make_user()
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        active = await client.get("/admin/sessions/active-count", headers=auth_headers(user))
        latency = await client.get("/admin/latency", headers=auth_headers(user))
    assert active.status_code == 403
    assert latency.status_code == 403


async def test_admin_active_count_and_latency(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
) -> None:
    """NFR-CAP-1 and NFR-LAT-1: admin sees capacity usage and pooled latency per session."""
    admin = await make_user()
    interview_env.admins.add(UserId(admin))
    service = interview_env.build_service()
    async with api_client_factory(interview_env.register(service)) as client:
        count = await client.get("/admin/sessions/active-count", headers=auth_headers(admin))
        latency = await client.get("/admin/latency", headers=auth_headers(admin))
    assert count.json() == {"active": 0, "capacity": 2}
    assert latency.status_code == 200
    assert latency.json()["sessions"] == 0
    assert latency.json()["items"] == []


async def test_session_creation_is_rate_limited(
    interview_env: InterviewEnv,
    api_client_factory,
    make_user,
    auth_headers,  # type: ignore[no-untyped-def]
    monkeypatch,  # type: ignore[no-untyped-def]
) -> None:
    """SECURITY §3: RATE_LIMIT_SESSIONS is enforced by slowapi (429 rate_limited, not daily cap)."""
    user = await make_user()
    service = interview_env.build_service()
    tight = Settings(APP_ENV="test", RATE_LIMIT_SESSIONS="1/minute", _env_file=None)  # type: ignore[call-arg]
    monkeypatch.setattr(interview_router, "get_settings", lambda: tight)
    limiter.reset()
    try:
        async with api_client_factory(interview_env.register(service)) as client:
            limiter.enabled = True
            first = await _create(client, auth_headers(user))
            second = await _create(client, auth_headers(user))
    finally:
        limiter.enabled = False
        limiter.reset()
    assert first.status_code == 201
    assert second.status_code == 429
    assert second.json()["code"] == "rate_limited"
