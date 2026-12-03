"""identity HTTP routes over the real service and Postgres (API.md identity, FR-ACC-2..5).

Every owned resource has a "user B gets 404 for user A's data" check. Requests use the
``test:<uuid>`` bearer tokens from the root conftest.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy import text

from mockos.shared.config import Settings
from mockos.shared.db import SessionFactory
from mockos.shared.tasks import supervisor
from mockos.shared.types import UserId, new_id

Headers = Callable[[UUID], dict[str, str]]


async def _count(factory: SessionFactory, sql: str, **params: object) -> int:
    async with factory() as s:
        return int((await s.execute(text(sql), params)).scalar_one())


async def _onboard(
    client: httpx.AsyncClient, headers: dict[str, str], body: dict[str, Any]
) -> None:
    r = await client.put("/me/profile", json=body, headers=headers)
    assert r.status_code == 200, r.text


# --- FR-ACC-2 onboarding ----------------------------------------------------------------


async def test_fr_acc_2_me_before_onboarding_has_default_access(
    identity, api_client_factory, make_user, auth_headers: Headers
) -> None:
    user = await make_user()
    async with api_client_factory(identity.register) as client:
        r = await client.get("/me", headers=auth_headers(user))
    assert r.status_code == 200
    body = r.json()
    assert body["profile"] is None
    assert body["onboarding_complete"] is False
    assert body["access"] == {"has_access": True, "access_until": None}


async def test_fr_acc_2_onboarding_completes_profile(
    identity, api_client_factory, make_user, auth_headers: Headers, profile_body
) -> None:
    user = await make_user()
    async with api_client_factory(identity.register) as client:
        r = await client.put("/me/profile", json=profile_body, headers=auth_headers(user))
        me = await client.get("/me", headers=auth_headers(user))
    assert r.status_code == 200
    assert r.json()["onboarding_complete"] is True
    assert me.json()["profile"]["full_name"] == "Asha Rao"
    assert me.json()["profile"]["target_companies"] == ["acme"]


async def test_fr_acc_2_onboarding_without_adult_confirmation_is_422(
    identity, api_client_factory, make_user, auth_headers: Headers, profile_body
) -> None:
    """SECURITY.md §7: confirm_adult=false is refused and no profile is written."""
    user = await make_user()
    async with api_client_factory(identity.register) as client:
        r = await client.put(
            "/me/profile", json={**profile_body, "confirm_adult": False}, headers=auth_headers(user)
        )
    assert r.status_code == 422
    assert r.json()["code"] == "invalid_request"
    assert await _count(identity.session_factory, "SELECT count(*) FROM app.profiles") == 0


async def test_fr_acc_2_onboarding_rejects_bad_branch(
    identity, api_client_factory, make_user, auth_headers: Headers, profile_body
) -> None:
    user = await make_user()
    async with api_client_factory(identity.register) as client:
        r = await client.put(
            "/me/profile", json={**profile_body, "branch": "law"}, headers=auth_headers(user)
        )
    assert r.status_code == 422


# --- FR-ACC-3 consent ---------------------------------------------------------------------


async def test_fr_acc_3_consent_grant_and_revoke_over_http(
    identity, api_client_factory, make_user, auth_headers: Headers, profile_body
) -> None:
    user = await make_user()
    headers = auth_headers(user)
    async with api_client_factory(identity.register) as client:
        await _onboard(client, headers, profile_body)
        granted = await client.put("/me/consent", json={"corpus_consent": True}, headers=headers)
        revoked = await client.put("/me/consent", json={"corpus_consent": False}, headers=headers)
    assert granted.json()["corpus_consent"] is True
    assert granted.json()["corpus_consent_at"] is not None
    assert revoked.json() == {"corpus_consent": False, "corpus_consent_at": None}


async def test_fr_acc_3_consent_before_onboarding_is_422(
    identity, api_client_factory, make_user, auth_headers: Headers
) -> None:
    user = await make_user()
    async with api_client_factory(identity.register) as client:
        r = await client.put(
            "/me/consent", json={"corpus_consent": True}, headers=auth_headers(user)
        )
    assert r.status_code == 422


# --- FR-ACC-4 resume ----------------------------------------------------------------------


async def test_fr_acc_4_pdf_upload_is_202_then_parsed_in_background(
    identity, api_client_factory, make_user, auth_headers: Headers, pdf_factory
) -> None:
    """The real PyMuPDF extractor feeds the parser text wrapped as <resume> data."""
    user = await make_user()
    headers = auth_headers(user)
    pdf = pdf_factory("Experienced in Python and SQL")
    async with api_client_factory(identity.register) as client:
        up = await client.post(
            "/me/resume", files={"file": ("cv.pdf", pdf, "application/pdf")}, headers=headers
        )
        assert up.status_code == 202
        assert up.json()["parse_status"] == "pending"
        await supervisor().drain()
        got = await client.get("/me/resume", headers=headers)

    assert got.status_code == 200
    body = got.json()
    assert body["resume_id"] == up.json()["resume_id"]
    assert body["parse_status"] == "ready"
    assert body["parsed"]["skills"] == ["Python", "SQL"]
    assert body["parsed"]["projects"][0]["name"] == "Ledger"
    (sent,) = identity.parser.texts
    assert sent.startswith("<resume>\n")
    assert "Python and SQL" in sent
    assert list(identity.storage.files) == [f"{user}/{body['resume_id']}.pdf"]


async def test_fr_acc_4_non_pdf_upload_is_422(
    identity, api_client_factory, make_user, auth_headers: Headers
) -> None:
    user = await make_user()
    async with api_client_factory(identity.register) as client:
        r = await client.post(
            "/me/resume",
            files={"file": ("cv.pdf", b"PK\x03\x04 not a pdf", "application/pdf")},
            headers=auth_headers(user),
        )
    assert r.status_code == 422
    assert identity.storage.files == {}


async def test_fr_acc_4_oversize_upload_is_413(
    identity, api_client_factory, make_user, auth_headers: Headers, settings: Settings
) -> None:
    user = await make_user()
    too_big = b"%PDF-" + b"0" * settings.RESUME_MAX_BYTES
    async with api_client_factory(identity.register) as client:
        r = await client.post(
            "/me/resume",
            files={"file": ("cv.pdf", too_big, "application/pdf")},
            headers=auth_headers(user),
        )
    assert r.status_code == 413
    assert r.json()["code"] == "payload_too_large"
    assert identity.storage.files == {}


async def test_fr_acc_4_parser_failure_is_reported_as_failed(
    identity, api_client_factory, make_user, auth_headers: Headers, pdf_factory
) -> None:
    user = await make_user()
    identity.parser.fail = True
    async with api_client_factory(identity.register) as client:
        await client.post(
            "/me/resume",
            files={"file": ("cv.pdf", pdf_factory("Go"), "application/pdf")},
            headers=auth_headers(user),
        )
        await supervisor().drain()
        got = await client.get("/me/resume", headers=auth_headers(user))
    assert got.json()["parse_status"] == "failed"
    assert got.json()["parsed"] is None


async def test_fr_acc_4_get_resume_is_404_before_upload(
    identity, api_client_factory, make_user, auth_headers: Headers
) -> None:
    user = await make_user()
    async with api_client_factory(identity.register) as client:
        r = await client.get("/me/resume", headers=auth_headers(user))
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"


async def test_fr_acc_4_new_upload_replaces_previous_resume(
    identity, api_client_factory, make_user, auth_headers: Headers, pdf_factory
) -> None:
    user = await make_user()
    headers = auth_headers(user)
    async with api_client_factory(identity.register) as client:
        first = await client.post(
            "/me/resume",
            files={"file": ("a.pdf", pdf_factory("one"), "application/pdf")},
            headers=headers,
        )
        second = await client.post(
            "/me/resume",
            files={"file": ("b.pdf", pdf_factory("two"), "application/pdf")},
            headers=headers,
        )
        await supervisor().drain()
    assert first.json()["resume_id"] != second.json()["resume_id"]
    assert await _count(identity.session_factory, "SELECT count(*) FROM app.resumes") == 1
    assert list(identity.storage.files) == [f"{user}/{second.json()['resume_id']}.pdf"]


# --- FR-ACC-5 resume deletion & ownership ----------------------------------------------------


async def test_fr_acc_5_delete_resume_removes_file_and_row(
    identity, api_client_factory, make_user, auth_headers: Headers, pdf_factory
) -> None:
    user = await make_user()
    headers = auth_headers(user)
    async with api_client_factory(identity.register) as client:
        await client.post(
            "/me/resume",
            files={"file": ("cv.pdf", pdf_factory("Go"), "application/pdf")},
            headers=headers,
        )
        await supervisor().drain()
        deleted = await client.delete("/me/resume", headers=headers)
        after = await client.get("/me/resume", headers=headers)
    assert deleted.status_code == 204
    assert after.status_code == 404
    assert identity.storage.files == {}


async def test_fr_acc_5_user_b_cannot_read_or_delete_user_a_resume(
    identity, api_client_factory, make_user, auth_headers: Headers, pdf_factory
) -> None:
    """Ownership: B sees 404 for A's resume and B's delete leaves A's data intact."""
    alice, bob = await make_user(), await make_user()
    async with api_client_factory(identity.register) as client:
        await client.post(
            "/me/resume",
            files={"file": ("cv.pdf", pdf_factory("Go"), "application/pdf")},
            headers=auth_headers(alice),
        )
        await supervisor().drain()
        bob_get = await client.get("/me/resume", headers=auth_headers(bob))
        await client.delete("/me/resume", headers=auth_headers(bob))
        alice_get = await client.get("/me/resume", headers=auth_headers(alice))
    assert bob_get.status_code == 404
    assert alice_get.status_code == 200
    assert len(identity.storage.files) == 1


# --- FR-ACC-5 account deletion ---------------------------------------------------------------


async def test_fr_acc_5_delete_account_requires_literal_confirmation(
    identity, api_client_factory, make_user, auth_headers: Headers
) -> None:
    user = await make_user()
    async with api_client_factory(identity.register) as client:
        missing = await client.request("DELETE", "/me", json={}, headers=auth_headers(user))
        wrong = await client.request(
            "DELETE", "/me", json={"confirm": "yes"}, headers=auth_headers(user)
        )
    assert missing.status_code == 422
    assert wrong.status_code == 422
    assert await _count(identity.session_factory, "SELECT count(*) FROM auth.users") == 1


async def test_fr_acc_5_delete_account_removes_files_auth_user_and_app_rows(
    identity, api_client_factory, make_user, auth_headers: Headers, pdf_factory, profile_body
) -> None:
    user = await make_user()
    headers = auth_headers(user)
    async with api_client_factory(identity.register) as client:
        await _onboard(client, headers, profile_body)
        await client.put("/me/consent", json={"corpus_consent": True}, headers=headers)
        await client.post(
            "/me/resume",
            files={"file": ("cv.pdf", pdf_factory("Go"), "application/pdf")},
            headers=headers,
        )
        await supervisor().drain()
        assert identity.storage.files
        r = await client.request("DELETE", "/me", json={"confirm": "DELETE"}, headers=headers)
    assert r.status_code == 204
    assert identity.storage.files == {}
    assert await _count(identity.session_factory, "SELECT count(*) FROM auth.users") == 0
    assert await _count(identity.session_factory, "SELECT count(*) FROM app.profiles") == 0
    assert await _count(identity.session_factory, "SELECT count(*) FROM app.resumes") == 0


# --- FR-CORP-4 gift codes & FR-ACC-5 access window --------------------------------------------


async def _issue(identity, issuer: UserId) -> str:
    assert identity.service is not None
    return await identity.service.issue_gift_code(issuer, new_id())


async def test_fr_corp_4_gift_code_extends_access_once(
    identity, api_client_factory, make_user, auth_headers: Headers, profile_body, settings: Settings
) -> None:
    user = await make_user()
    headers = auth_headers(user)
    code = await _issue(identity, await make_user())
    async with api_client_factory(identity.register) as client:
        await _onboard(client, headers, profile_body)
        first = await client.post("/gift-codes/redeem", json={"code": code}, headers=headers)
        second = await client.post("/gift-codes/redeem", json={"code": code}, headers=headers)
        me = await client.get("/me", headers=headers)
    assert first.status_code == 200
    until = datetime.fromisoformat(first.json()["access_until"])
    assert abs((until - datetime.now(UTC)) - timedelta(days=settings.GIFT_CODE_DAYS)) < timedelta(
        minutes=1
    )
    assert second.status_code == 409
    assert second.json()["code"] == "gift_code_redeemed"
    assert me.json()["access"]["has_access"] is True


async def test_fr_corp_4_unknown_gift_code_is_404(
    identity, api_client_factory, make_user, auth_headers: Headers, profile_body
) -> None:
    user = await make_user()
    async with api_client_factory(identity.register) as client:
        await _onboard(client, auth_headers(user), profile_body)
        r = await client.post(
            "/gift-codes/redeem", json={"code": "ZZZZZZZZZZ"}, headers=auth_headers(user)
        )
    assert r.status_code == 404


async def test_fr_corp_4_concurrent_redeem_grants_exactly_once(
    identity, api_client_factory, make_user, auth_headers: Headers, profile_body
) -> None:
    """Atomic redemption: two users racing for one code -> one 200 and one 409."""
    alice, bob = await make_user(), await make_user()
    code = await _issue(identity, await make_user())
    async with api_client_factory(identity.register) as client:
        await _onboard(client, auth_headers(alice), profile_body)
        await _onboard(client, auth_headers(bob), profile_body)
        results = await asyncio.gather(
            client.post("/gift-codes/redeem", json={"code": code}, headers=auth_headers(alice)),
            client.post("/gift-codes/redeem", json={"code": code}, headers=auth_headers(bob)),
        )
    statuses = sorted(r.status_code for r in results)
    assert statuses == [200, 409]


async def test_fr_corp_4_expired_gift_code_is_409(
    identity, api_client_factory, make_user, auth_headers: Headers, profile_body
) -> None:
    user = await make_user()
    code = await _issue(identity, await make_user())
    async with identity.session_factory() as s:
        await s.execute(
            text("UPDATE app.gift_codes SET expires_at = now() - interval '1 day' WHERE code = :c"),
            {"c": code},
        )
        await s.commit()
    async with api_client_factory(identity.register) as client:
        await _onboard(client, auth_headers(user), profile_body)
        r = await client.post("/gift-codes/redeem", json={"code": code}, headers=auth_headers(user))
    assert r.status_code == 409
    assert r.json()["code"] == "gift_code_expired"


async def test_fr_acc_5_lapsed_access_window_is_reported(
    identity, api_client_factory, make_user, auth_headers: Headers, profile_body
) -> None:
    """OQ-1: a past access_until is reported as has_access=false."""
    user = await make_user()
    async with api_client_factory(identity.register) as client:
        await _onboard(client, auth_headers(user), profile_body)
        async with identity.session_factory() as s:
            await s.execute(text("UPDATE app.profiles SET access_until = now() - interval '1 day'"))
            await s.commit()
        r = await client.get("/me", headers=auth_headers(user))
    assert r.json()["access"]["has_access"] is False
    assert r.json()["access"]["access_until"] is not None


# --- FR-ACC-1 bearer required on every identity route ------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/me"),
        ("PUT", "/me/profile"),
        ("PUT", "/me/consent"),
        ("GET", "/me/resume"),
        ("DELETE", "/me/resume"),
        ("DELETE", "/me"),
        ("POST", "/gift-codes/redeem"),
    ],
)
async def test_fr_acc_1_identity_routes_require_bearer_token(
    identity, api_client_factory, method: str, path: str
) -> None:
    async with api_client_factory(identity.register) as client:
        r = await client.request(method, path, json={})
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "unauthorized"
