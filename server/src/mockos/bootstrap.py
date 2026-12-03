"""Composition root: builds providers, repositories and services and wires them together.

Only this file (and ``main.py``) may import concrete ``persistence``/``providers`` classes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncEngine

from mockos.shared import tasks
from mockos.shared.auth import JwtVerifier, TokenVerifier
from mockos.shared.config import Settings
from mockos.shared.db import SessionFactory, create_engine, create_session_factory
from mockos.shared.di import ServiceRegistry
from mockos.shared.events import EventBus

logger = logging.getLogger(__name__)


@dataclass
class Container:
    settings: Settings
    registry: ServiceRegistry
    bus: EventBus
    engine: AsyncEngine | None = None
    session_factory: SessionFactory | None = None
    _closers: list[object] = field(default_factory=list)

    async def startup(self) -> None:
        """Run startup recovery hooks (e.g. mark stale active sessions interrupted)."""

    async def readiness_probe(self) -> bool:
        """Extra readiness checks (Piston reachability) registered by modules."""
        return True

    async def aclose(self) -> None:
        await tasks.supervisor().shutdown()
        if self.engine is not None:
            await self.engine.dispose()


def build_container(settings: Settings) -> Container:
    tasks.configure(settings.BACKGROUND_TASK_CONCURRENCY)
    registry = ServiceRegistry()
    bus = EventBus()
    container = Container(settings=settings, registry=registry, bus=bus)

    if settings.DATABASE_URL is not None:
        container.engine = create_engine(
            settings.DATABASE_URL.get_secret_value(),
            pool_size=settings.DB_POOL_SIZE,
            max_overflow=settings.DB_MAX_OVERFLOW,
            statement_cache_size=settings.DB_STATEMENT_CACHE_SIZE,
        )
        container.session_factory = create_session_factory(container.engine)

    jwks_url = settings.jwks_url
    if jwks_url:
        registry.register(
            TokenVerifier,  # type: ignore[type-abstract]
            JwtVerifier(
                jwks_url,
                audience=settings.JWT_AUDIENCE,
                issuer=settings.jwt_issuer,
                algorithms=settings.JWT_ALGORITHMS,
                cache_ttl_s=settings.JWKS_CACHE_TTL_S,
            ),
        )
    return container
