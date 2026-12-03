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
