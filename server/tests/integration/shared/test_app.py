"""App wiring: ops routes, auth dependency, problem+json errors."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from mockos.shared.types import new_id


async def test_healthz_is_public(api_client_factory) -> None:
    async with api_client_factory() as client:
        r = await client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_readyz_without_db_is_unavailable(api_client_factory) -> None:
    async with api_client_factory() as client:
        r = await client.get("/readyz")
    assert r.status_code == 503


async def test_missing_token_is_problem_json_401(api_client_factory) -> None:
    async with api_client_factory() as client:
        r = await client.get("/me")
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "unauthorized"


async def test_admin_route_forbidden_without_admin_checker(
    api_client_factory,
    auth_headers: Callable[[UUID], dict[str, str]],
) -> None:
    async with api_client_factory() as client:
        r = await client.get("/admin/latency", headers=auth_headers(new_id()))
    assert r.status_code == 403
    assert r.json()["code"] == "forbidden"


def test_only_the_documented_routes_are_public() -> None:
    """SECURITY §1 / API.md: every operation without a bearer requirement is documented as public.

    Auth dependencies register the HTTPBearer scheme, so guarded operations carry ``security``.
    """
    from mockos.main import create_app
    from mockos.shared.config import Settings

    app = create_app(Settings(APP_ENV="test", _env_file=None))  # type: ignore[call-arg]
    paths = app.openapi()["paths"]
    public = {
        f"{path}:{method}"
        for path, ops in paths.items()
        for method, op in ops.items()
        if "security" not in op
    }
    assert public == {
        "/api/v1/healthz:get",
        "/api/v1/readyz:get",
        "/api/v1/modes:get",
        "/api/v1/languages:get",
        "/api/v1/share/{token}:get",
    }


def test_pydantic_ai_prompt_content_is_not_exported(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """SECURITY §7: prompts carry candidate speech, resume and code; Logfire must not get them."""
    import mockos.main as main
    from mockos.shared.config import Settings

    seen: dict[str, object] = {}
    monkeypatch.setattr(main.logfire, "configure", lambda **kwargs: None)
    monkeypatch.setattr(main.logfire, "instrument_fastapi", lambda app: None)
    monkeypatch.setattr(main.logfire, "instrument_httpx", lambda: None)

    def record_pydantic_ai(*args: object, **kwargs: object) -> None:
        seen.update(kwargs)

    monkeypatch.setattr(main.logfire, "instrument_pydantic_ai", record_pydantic_ai)
    from pydantic import SecretStr

    main.create_app(
        Settings(APP_ENV="test", LOGFIRE_TOKEN=SecretStr("t"), _env_file=None)  # type: ignore[call-arg]
    )
    assert seen.get("include_content") is False
