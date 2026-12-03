"""FastAPI app factory: mounts module routers, error handlers, CORS and the lifespan.

Importing this module (and calling ``create_app``) needs no env vars, network or secrets,
so ``scripts/export_contracts.py`` can dump OpenAPI deterministically.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import logfire
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from mockos.bootstrap import Container, build_container
from mockos.modules.agents.api.router import router as agents_router
from mockos.modules.code_exec.api.router import router as code_exec_router
from mockos.modules.corpus.api.router import router as corpus_router
from mockos.modules.evaluation.api.router import router as evaluation_router
from mockos.modules.identity.api.router import router as identity_router
from mockos.modules.interview.api.router import router as interview_router
from mockos.modules.voice.api.router import router as voice_router
from mockos.shared.config import Settings, get_settings
from mockos.shared.errors import install_error_handlers
from mockos.shared.ratelimit import install_rate_limiting

API_PREFIX = "/api/v1"
API_VERSION = "1.0.0"


class HealthStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: str


def _operation_id(route: APIRoute) -> str:
    """Operation IDs are the handler names: ``<module>_<verb>_<noun>`` (API.md §1)."""
    return route.name


def _ops_router() -> APIRouter:
    router = APIRouter(tags=["ops"])

    @router.get("/healthz", response_model=HealthStatus)
    async def ops_get_health() -> HealthStatus:
        """Liveness (*public*)."""
        return HealthStatus(status="ok")

    @router.get(
        "/readyz",
        response_model=HealthStatus,
        responses={503: {"model": HealthStatus, "description": "Not ready"}},
    )
    async def ops_get_readiness(request: Request, response: Response) -> HealthStatus:
        """DB + Piston reachable (*public*, no details)."""
        container: Container | None = getattr(request.app.state, "container", None)
        ok = container is not None and await _ready(container)
        if not ok:
            response.status_code = 503
        return HealthStatus(status="ok" if ok else "unavailable")

    return router


async def _ready(container: Container) -> bool:
    if container.engine is None:
        return False
    try:
        async with container.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        return False
    return await container.readiness_probe()


def create_app(
    settings: Settings | None = None,
    *,
    container: Container | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        owned = container is None
        c = container or await build_container(settings)
        app.state.container = c
        app.state.registry = c.registry
        await c.startup()
        try:
            yield
        finally:
            if owned:
                await c.aclose()

    is_local = settings.APP_ENV == "local"
    app = FastAPI(
        title="MockOS API",
        version=API_VERSION,
        lifespan=lifespan,
        docs_url="/docs" if is_local else None,
        redoc_url=None,
        openapi_url="/openapi.json",
        generate_unique_id_function=_operation_id,
    )
    if container is not None:
        app.state.container = container
        app.state.registry = container.registry

    install_error_handlers(app)
    install_rate_limiting(app, enabled=settings.APP_ENV != "test")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    for router in (
        _ops_router(),
        identity_router,
        interview_router,
        voice_router,
        code_exec_router,
        evaluation_router,
        corpus_router,
        agents_router,
    ):
        app.include_router(router, prefix=API_PREFIX)

    if settings.LOGFIRE_TOKEN is not None:
        logfire.configure(
            token=settings.LOGFIRE_TOKEN.get_secret_value(),
            environment=settings.APP_ENV,
            service_name="mockos-server",
        )
        logfire.instrument_fastapi(app)
        logfire.instrument_httpx()
        # Prompts carry candidate speech, resume and code: never export their content.
        logfire.instrument_pydantic_ai(include_content=False)
    return app


app = create_app()
