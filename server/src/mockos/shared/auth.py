"""Supabase JWT verification (PyJWT + PyJWKClient) and FastAPI auth dependencies.

``current_user`` requires a valid bearer token; ``admin_user`` additionally requires the
profile admin flag, checked through an ``AdminChecker`` registered by ``bootstrap.py``
(implemented by the identity module), so ``shared`` never imports a module.
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Protocol
from uuid import UUID

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict

from mockos.shared.di import registry_of
from mockos.shared.errors import ForbiddenError, ServiceUnavailableError, UnauthorizedError
from mockos.shared.types import UserId


class AuthenticatedUser(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: UserId
    email: str | None = None


class TokenVerifier(Protocol):
    async def verify(self, token: str) -> AuthenticatedUser: ...


class AdminChecker(Protocol):
    async def is_admin(self, user_id: UserId) -> bool: ...


class JwtVerifier:
    """Verifies Supabase access tokens against the project's JWKS (asymmetric keys)."""

    def __init__(
        self,
        jwks_url: str,
        *,
        audience: str,
        issuer: str,  # required: PyJWT skips the iss check when it is None
        algorithms: list[str],
        cache_ttl_s: int = 600,
    ) -> None:
        self._jwks = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=cache_ttl_s)
        self._audience = audience
        self._issuer = issuer
        self._algorithms = algorithms

    async def verify(self, token: str) -> AuthenticatedUser:
        try:
            # PyJWKClient fetches over urllib (sync); keys are cached, so the thread hop is cheap.
            signing_key = await asyncio.to_thread(self._jwks.get_signing_key_from_jwt, token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=self._algorithms,
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "sub", "aud"]},
            )
            return AuthenticatedUser(
                user_id=UserId(UUID(str(claims["sub"]))), email=claims.get("email")
            )
        except (jwt.PyJWTError, ValueError, KeyError) as exc:
            raise UnauthorizedError("invalid or expired token") from exc


_bearer = HTTPBearer(auto_error=False, description="Supabase access token")


async def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("missing bearer token")
    verifier = registry_of(request.app).maybe(TokenVerifier)  # type: ignore[type-abstract]
    if verifier is None:
        raise ServiceUnavailableError("authentication is not configured")
    return await verifier.verify(credentials.credentials)


CurrentUser = Annotated[AuthenticatedUser, Depends(current_user)]


async def admin_user(request: Request, user: CurrentUser) -> AuthenticatedUser:
    checker = registry_of(request.app).maybe(AdminChecker)  # type: ignore[type-abstract]
    if checker is None or not await checker.is_admin(user.user_id):
        raise ForbiddenError("admin only")
    return user


AdminUser = Annotated[AuthenticatedUser, Depends(admin_user)]
