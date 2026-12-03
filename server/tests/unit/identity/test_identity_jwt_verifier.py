"""FR-ACC-1 / NFR-SEC-1: Supabase JWT verification in ``shared.auth.JwtVerifier``.

Keys are generated locally and the JWKS client is replaced by a fake, so no network is used.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from mockos.shared import auth as auth_module
from mockos.shared.auth import JwtVerifier
from mockos.shared.errors import UnauthorizedError

AUDIENCE = "authenticated"
ISSUER = "https://project.example.test/auth/v1"


class FakeJwkClient:
    def __init__(self, public_key: object) -> None:
        self._public_key = public_key

    def get_signing_key_from_jwt(self, token: str) -> SimpleNamespace:
        return SimpleNamespace(key=self._public_key)


@pytest.fixture
def signing_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def verifier(
    monkeypatch: pytest.MonkeyPatch, signing_key: ec.EllipticCurvePrivateKey
) -> JwtVerifier:
    public_key = signing_key.public_key()
    monkeypatch.setattr(
        auth_module.jwt, "PyJWKClient", lambda *args, **kwargs: FakeJwkClient(public_key)
    )
    return JwtVerifier(
        "https://project.example.test/auth/v1/.well-known/jwks.json",
        audience=AUDIENCE,
        issuer=ISSUER,
        algorithms=["ES256"],
    )


def _claims(**overrides: Any) -> dict[str, Any]:
    claims: dict[str, Any] = {
        "sub": str(uuid4()),
        "aud": AUDIENCE,
        "iss": ISSUER,
        "exp": int(time.time()) + 300,
        "email": "candidate@example.test",
    }
    claims.update(overrides)
    return claims


async def test_fr_acc_1_valid_token_yields_user_id_and_email(
    verifier: JwtVerifier, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    claims = _claims()
    token = jwt.encode(claims, signing_key, algorithm="ES256")
    user = await verifier.verify(token)
    assert str(user.user_id) == claims["sub"]
    assert user.email == "candidate@example.test"


async def test_fr_acc_1_expired_token_is_rejected(
    verifier: JwtVerifier, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    token = jwt.encode(_claims(exp=int(time.time()) - 5), signing_key, algorithm="ES256")
    with pytest.raises(UnauthorizedError):
        await verifier.verify(token)


async def test_fr_acc_1_wrong_audience_is_rejected(
    verifier: JwtVerifier, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    token = jwt.encode(_claims(aud="anon"), signing_key, algorithm="ES256")
    with pytest.raises(UnauthorizedError):
        await verifier.verify(token)


async def test_fr_acc_1_wrong_issuer_is_rejected(
    verifier: JwtVerifier, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    token = jwt.encode(_claims(iss="https://evil.example.test"), signing_key, algorithm="ES256")
    with pytest.raises(UnauthorizedError):
        await verifier.verify(token)


async def test_fr_acc_1_token_without_subject_is_rejected(
    verifier: JwtVerifier, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    claims = _claims()
    del claims["sub"]
    token = jwt.encode(claims, signing_key, algorithm="ES256")
    with pytest.raises(UnauthorizedError):
        await verifier.verify(token)


async def test_fr_acc_1_non_uuid_subject_is_rejected(
    verifier: JwtVerifier, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    token = jwt.encode(_claims(sub="not-a-uuid"), signing_key, algorithm="ES256")
    with pytest.raises(UnauthorizedError):
        await verifier.verify(token)


async def test_fr_acc_1_token_signed_by_another_key_is_rejected(
    verifier: JwtVerifier,
) -> None:
    attacker_key = ec.generate_private_key(ec.SECP256R1())
    token = jwt.encode(_claims(), attacker_key, algorithm="ES256")
    with pytest.raises(UnauthorizedError):
        await verifier.verify(token)


async def test_nfr_sec_1_hs256_downgrade_is_rejected(verifier: JwtVerifier) -> None:
    """Algorithm confusion: an HMAC token must not verify against the asymmetric key path."""
    token = jwt.encode(_claims(), "x" * 32, algorithm="HS256")
    with pytest.raises(UnauthorizedError):
        await verifier.verify(token)


async def test_fr_acc_1_garbage_token_is_rejected(verifier: JwtVerifier) -> None:
    with pytest.raises(UnauthorizedError):
        await verifier.verify("not.a.jwt")
