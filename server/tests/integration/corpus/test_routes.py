"""Corpus HTTP routes against Postgres+pgvector: contributions (FR-CORP-4), admin review and
question bank (FR-ADM-1), ownership, admin 403s and the contribution rate limit."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from tests.integration.corpus.conftest import SEED_COMPANIES, assessment, build_wiring
from tests.unit.corpus.fakes import FakeAgents

from mockos.modules.corpus.api import router as corpus_router
from mockos.shared.config import Settings
from mockos.shared.db import SessionFactory
from mockos.shared.ratelimit import limiter
from mockos.shared.types import UserId

type Headers = Callable[[UUID], dict[str, str]]
type Client = httpx.AsyncClient

RAW = "They asked me to implement an LRU cache and explain its complexity in the DSA round."


async def _seeded_wiring(clean_db: SessionFactory, agents: FakeAgents | None = None) -> Any:
    wiring = build_wiring(clean_db, agents=agents)
    await wiring.service.load_companies(SEED_COMPANIES)
    return wiring


def _register(wiring: Any) -> Callable[[Any, Any], None]:
    def _do(registry: Any, _bus: Any) -> None:
        from tests.integration.corpus.conftest import register_corpus

        register_corpus(wiring, registry)

    return _do


async def test_create_contribution_accepted_returns_gift_code(
    api_client_factory: Callable[..., Any],
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Headers,
) -> None:
    """FR-CORP-4: an accepted contribution returns a gift code and its questions are stored."""
    agents = FakeAgents(assessment=assessment(0.9, 0.8, ["Implement an LRU cache in O(1)?"]))
    wiring = await _seeded_wiring(clean_db, agents)
    user = UUID(str(await make_user()))
    async with api_client_factory(_register(wiring)) as client:
        resp = await client.post(
            "/contributions",
            json={"company_slug": "TCS NQT", "round_type": "DSA round", "raw_text": RAW},
            headers=auth_headers(user),
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["status"] == "accepted"
        assert body["gift_code"] == "GIFT000001"
        assert body["company_slug"] == "tcs-nqt"
        listed = await client.get("/contributions", headers=auth_headers(user))
    assert listed.status_code == 200
    assert [i["contribution_id"] for i in listed.json()["items"]] == [body["contribution_id"]]


async def test_create_contribution_validates_body(
    api_client_factory: Callable[..., Any],
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Headers,
) -> None:
    wiring = await _seeded_wiring(clean_db)
    user = UUID(str(await make_user()))
    async with api_client_factory(_register(wiring)) as client:
        resp = await client.post(
            "/contributions",
            json={"company_slug": "tcs", "round_type": "dsa", "raw_text": "short"},
            headers=auth_headers(user),
        )
    assert resp.status_code == 422
    assert resp.headers["content-type"].startswith("application/problem+json")


async def test_unauthenticated_contribution_is_rejected(
    api_client_factory: Callable[..., Any], clean_db: SessionFactory
) -> None:
    wiring = await _seeded_wiring(clean_db)
    async with api_client_factory(_register(wiring)) as client:
        resp = await client.post(
            "/contributions",
            json={"company_slug": "tcs", "round_type": "dsa", "raw_text": RAW},
        )
    assert resp.status_code == 401


async def test_contributions_list_is_owner_only(
    api_client_factory: Callable[..., Any],
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Headers,
) -> None:
    """Ownership: user B never sees user A's contributions (SECURITY.md §1)."""
    agents = FakeAgents(assessment=assessment(0.5, 0.5))
    wiring = await _seeded_wiring(clean_db, agents)
    alice = UUID(str(await make_user()))
    bob = UUID(str(await make_user()))
    async with api_client_factory(_register(wiring)) as client:
        created = await client.post(
            "/contributions",
            json={"company_slug": "tcs-nqt", "round_type": "dsa", "raw_text": RAW},
            headers=auth_headers(alice),
        )
        assert created.status_code == 201
        bob_list = await client.get("/contributions", headers=auth_headers(bob))
        alice_list = await client.get("/contributions", headers=auth_headers(alice))
    assert bob_list.json()["items"] == []
    assert [i["contribution_id"] for i in alice_list.json()["items"]] == [
        created.json()["contribution_id"]
    ]


async def test_admin_routes_forbid_non_admins(
    api_client_factory: Callable[..., Any],
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Headers,
) -> None:
    """FR-ADM-1: admin routes return 403 for authenticated non-admins."""
    wiring = await _seeded_wiring(clean_db)
    user = UUID(str(await make_user()))
    async with api_client_factory(_register(wiring)) as client:
        for method, path in [
            ("GET", "/admin/contributions"),
            ("GET", "/admin/questions"),
            ("POST", f"/admin/contributions/{uuid4()}/decision"),
            ("GET", f"/admin/questions/{uuid4()}"),
        ]:
            resp = await client.request(method, path, headers=auth_headers(user), json={})
            assert resp.status_code == 403, (method, path)


async def test_admin_review_accept_and_conflict(
    api_client_factory: Callable[..., Any],
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Headers,
) -> None:
    """FR-ADM-1: admin sees the queue, accepts once (gift issued), and cannot decide twice."""
    agents = FakeAgents(assessment=assessment(0.5, 0.5, ["Explain consistent hashing briefly?"]))
    wiring = await _seeded_wiring(clean_db, agents)
    user = UUID(str(await make_user()))
    admin = UUID(str(await make_user()))
    wiring.admins.admins.add(admin)
    async with api_client_factory(_register(wiring)) as client:
        created = await client.post(
            "/contributions",
            json={"company_slug": "tcs-nqt", "round_type": "dsa", "raw_text": RAW},
            headers=auth_headers(user),
        )
        cid = created.json()["contribution_id"]
        queue = await client.get("/admin/contributions", headers=auth_headers(admin))
        assert queue.status_code == 200
        assert [i["contribution_id"] for i in queue.json()["items"]] == [cid]
        decided = await client.post(
            f"/admin/contributions/{cid}/decision",
            json={"decision": "accept", "note": "good"},
            headers=auth_headers(admin),
        )
        assert decided.status_code == 200, decided.text
        assert decided.json()["status"] == "accepted"
        assert decided.json()["reviewed_at"] is not None
        again = await client.post(
            f"/admin/contributions/{cid}/decision",
            json={"decision": "accept"},
            headers=auth_headers(admin),
        )
        missing = await client.post(
            f"/admin/contributions/{uuid4()}/decision",
            json={"decision": "reject"},
            headers=auth_headers(admin),
        )
    assert again.status_code == 409
    assert again.json()["code"] == "contribution_not_reviewable"
    assert missing.status_code == 404
    assert missing.json()["code"] == "contribution_not_found"
    assert wiring.gifts.issued
    assert wiring.gifts.issued[0][0] == UserId(user)


async def test_question_bank_crud_for_admin(
    api_client_factory: Callable[..., Any],
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Headers,
) -> None:
    """FR-ADM-1: admin creates, reads, replaces and deletes curated questions."""
    wiring = await _seeded_wiring(clean_db)
    admin = UUID(str(await make_user()))
    wiring.admins.admins.add(admin)
    payload = {
        "company_slug": "tcs-nqt",
        "branch": "cs",
        "round_type": "dsa",
        "topic": "arrays",
        "difficulty": "easy",
        "prompt": "Find the missing number in an array of 1..n.",
        "reference_notes": "Sum formula or XOR.",
    }
    async with api_client_factory(_register(wiring)) as client:
        headers = auth_headers(admin)
        created = await client.post("/admin/questions", json=payload, headers=headers)
        assert created.status_code == 201, created.text
        qid = created.json()["id"]
        assert created.json()["source"] == "curated"
        got = await client.get(f"/admin/questions/{qid}", headers=headers)
        assert got.json()["prompt"] == payload["prompt"]
        listed = await client.get("/admin/questions?company_slug=tcs-nqt", headers=headers)
        assert [q["id"] for q in listed.json()["items"]] == [qid]
        updated = await client.put(
            f"/admin/questions/{qid}",
            json=payload | {"topic": "xor", "prompt": "Find the missing number using XOR."},
            headers=headers,
        )
        assert updated.status_code == 200
        assert updated.json()["topic"] == "xor"
        deleted = await client.delete(f"/admin/questions/{qid}", headers=headers)
        assert deleted.status_code == 204
        gone = await client.get(f"/admin/questions/{qid}", headers=headers)
    assert gone.status_code == 404
    assert gone.json()["code"] == "question_not_found"


async def test_question_create_rejects_unknown_company(
    api_client_factory: Callable[..., Any],
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Headers,
) -> None:
    """Unknown companies are a 422, not an FK failure (500)."""
    wiring = await _seeded_wiring(clean_db)
    admin = UUID(str(await make_user()))
    wiring.admins.admins.add(admin)
    async with api_client_factory(_register(wiring)) as client:
        resp = await client.post(
            "/admin/questions",
            json={
                "company_slug": "no-such-company",
                "round_type": "dsa",
                "topic": "x",
                "difficulty": "easy",
                "prompt": "A reasonable prompt text?",
            },
            headers=auth_headers(admin),
        )
    assert resp.status_code == 422
    assert resp.json()["code"] == "unknown_company"


async def test_contribution_rate_limit_returns_429(
    api_client_factory: Callable[..., Any],
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Headers,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RATE_LIMIT_CONTRIBUTIONS is enforced with slowapi (SECURITY.md §3)."""
    agents = FakeAgents(assessment=assessment(0.5, 0.5))
    wiring = await _seeded_wiring(clean_db, agents)
    user = UUID(str(await make_user()))
    tight = Settings(APP_ENV="test", RATE_LIMIT_CONTRIBUTIONS="1/minute", _env_file=None)  # type: ignore[call-arg]
    monkeypatch.setattr(corpus_router, "get_settings", lambda: tight)
    body = {"company_slug": "tcs-nqt", "round_type": "dsa", "raw_text": RAW}
    limiter.reset()
    try:
        async with api_client_factory(_register(wiring)) as client:
            # create_app() disables the limiter for APP_ENV=test, so enable it after building.
            limiter.enabled = True
            first = await client.post("/contributions", json=body, headers=auth_headers(user))
            second = await client.post("/contributions", json=body, headers=auth_headers(user))
    finally:
        limiter.enabled = False
        limiter.reset()
    assert first.status_code == 201
    assert second.status_code == 429
    assert second.json()["code"] == "rate_limited"


async def test_admin_question_listing_follows_next_cursor(
    api_client_factory: Callable[..., Any],
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Headers,
) -> None:
    """API.md §1: keyset pages are followed via next_cursor; a bad cursor is a 422."""
    wiring = await _seeded_wiring(clean_db)
    admin = UUID(str(await make_user()))
    wiring.admins.admins.add(admin)
    async with api_client_factory(_register(wiring)) as client:
        headers = auth_headers(admin)
        for i in range(3):
            resp = await client.post(
                "/admin/questions",
                json={
                    "round_type": "dsa",
                    "topic": "arrays",
                    "difficulty": "easy",
                    "prompt": f"Paged question number {i} about arrays?",
                },
                headers=headers,
            )
            assert resp.status_code == 201
        first = await client.get("/admin/questions?limit=2", headers=headers)
        assert len(first.json()["items"]) == 2
        cursor = first.json()["next_cursor"]
        assert cursor is not None
        second = await client.get(f"/admin/questions?limit=2&cursor={cursor}", headers=headers)
        bad = await client.get("/admin/questions?cursor=not-a-cursor", headers=headers)
    seen = [q["id"] for q in first.json()["items"] + second.json()["items"]]
    assert len(seen) == len(set(seen)) == 3
    assert second.json()["next_cursor"] is None
    assert bad.status_code == 422
    assert bad.json()["code"] == "invalid_cursor"
