"""FR-ACC-1: GET /me accepts only a valid Supabase access token (real JwtVerifier, local ES256 key).

The JWKS client is a fake, so the test never touches the network.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from mockos.shared import auth as auth_module
from mockos.shared.auth import JwtVerifier, TokenVerifier
from mockos.shared.di import ServiceRegistry
from mockos.shared.events import EventBus

from .conftest import IdentityHarness

ISSUER = "https://project.example.test/auth/v1"


class _FakeJwks:
    def __init__(self, public_key: object) -> None:
        self._key = public_key

    def get_signing_key_from_jwt(self, token: str) -> SimpleNamespace:
        return SimpleNamespace(key=self._key)


@pytest.fixture
def signing_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def real_verifier(
    monkeypatch: pytest.MonkeyPatch, signing_key: ec.EllipticCurvePrivateKey
) -> JwtVerifier:
    public_key = signing_key.public_key()
    monkeypatch.setattr(
        auth_module.jwt, "PyJWKClient", lambda *args, **kwargs: _FakeJwks(public_key)
    )
    return JwtVerifier(
        "https://project.example.test/auth/v1/.well-known/jwks.json",
        audience="authenticated",
        issuer=ISSUER,
        algorithms=["ES256"],
    )


def _register_real_verifier(identity: IdentityHarness, verifier: JwtVerifier):
    def _register(registry: ServiceRegistry, bus: EventBus) -> None:
        registry.register(TokenVerifier, verifier)  # type: ignore[type-abstract]
        identity.register(registry, bus)

    return _register


def _token(key: ec.EllipticCurvePrivateKey, **overrides: object) -> str:
    claims: dict[str, object] = {
        "sub": str(uuid4()),
        "aud": "authenticated",
        "iss": ISSUER,
        "exp": int(time.time()) + 300,
        "email": "candidate@example.test",
    }
    claims.update(overrides)
    return jwt.encode(claims, key, algorithm="ES256")


async def test_fr_acc_1_me_accepts_valid_supabase_token(
    api_client_factory, identity, real_verifier, signing_key
) -> None:
    user_id = str(uuid4())
    token = _token(signing_key, sub=user_id)
    async with api_client_factory(_register_real_verifier(identity, real_verifier)) as client:
        r = await client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["user_id"] == user_id
    assert r.json()["email"] == "candidate@example.test"


async def test_fr_acc_1_me_rejects_missing_token(
    api_client_factory, identity, real_verifier
) -> None:
    async with api_client_factory(_register_real_verifier(identity, real_verifier)) as client:
        r = await client.get("/me")
    assert r.status_code == 401


async def test_fr_acc_1_me_rejects_expired_token(
    api_client_factory, identity, real_verifier, signing_key
) -> None:
    token = _token(signing_key, exp=int(time.time()) - 60)
    async with api_client_factory(_register_real_verifier(identity, real_verifier)) as client:
        r = await client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert r.json()["code"] == "unauthorized"


async def test_fr_acc_1_me_rejects_token_from_another_key(
    api_client_factory, identity, real_verifier
) -> None:
    forged = _token(ec.generate_private_key(ec.SECP256R1()))
    async with api_client_factory(_register_real_verifier(identity, real_verifier)) as client:
        r = await client.get("/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401


async def test_fr_acc_1_test_only_token_is_refused_with_real_verifier(
    api_client_factory, identity, real_verifier, make_user
) -> None:
    """The ``test:<uuid>`` shortcut exists only in tests with the fake verifier, never here."""
    user = await make_user()
    async with api_client_factory(_register_real_verifier(identity, real_verifier)) as client:
        r = await client.get("/me", headers={"Authorization": f"Bearer test:{user}"})
    assert r.status_code == 401
