"""evaluation routes: X-Ray report, Ghost Mode, share links (API.md evaluation)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel
from slowapi.util import get_remote_address

from mockos.modules.evaluation.api.schemas import (
    GhostResponse,
    ReportResponse,
    SharedReportResponse,
    ShareResponse,
)
from mockos.modules.evaluation.application.services import EvaluationService
from mockos.shared.auth import CurrentUser
from mockos.shared.config import get_settings
from mockos.shared.di import service
from mockos.shared.errors import problem_responses
from mockos.shared.ratelimit import limiter
from mockos.shared.types import SessionId

router = APIRouter(tags=["evaluation"], responses=problem_responses(422, 501))
_owned = problem_responses(401, 404)
Evaluation = Annotated[EvaluationService, Depends(service(EvaluationService))]


def _share_views_limit() -> str:
    """slowapi calls a zero-argument limit provider; the value comes from Settings."""
    return get_settings().RATE_LIMIT_SHARE_VIEWS


def _as[S: BaseModel](schema: type[S], view: BaseModel) -> S:
    """Application read models share field names with the HTTP schemas."""
    return schema.model_validate(view.model_dump())


@router.get("/reports/{session_id}", responses=_owned)
async def evaluation_get_report(
    user: CurrentUser, session_id: UUID, svc: Evaluation
) -> ReportResponse:
    """X-Ray report; poll until ``status == ready`` (FR-XRAY-5)."""
    view = await svc.get_report(user.user_id, SessionId(session_id))
    return _as(ReportResponse, view)


@router.get("/reports/{session_id}/ghost", responses=_owned)
async def evaluation_get_ghost(
    user: CurrentUser, session_id: UUID, svc: Evaluation
) -> GhostResponse:
    """Transcript + thought events for Ghost Mode (FR-GHOST-1..3)."""
    view = await svc.get_ghost(user.user_id, SessionId(session_id))
    return _as(GhostResponse, view)


@router.post(
    "/reports/{session_id}/share",
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 404, 409),
)
async def evaluation_create_share(
    user: CurrentUser, session_id: UUID, svc: Evaluation
) -> ShareResponse:
    """Create (or return) the opt-in share link (FR-XRAY-6)."""
    view = await svc.create_share(user.user_id, SessionId(session_id))
    return _as(ShareResponse, view)


@router.delete(
    "/reports/{session_id}/share", status_code=status.HTTP_204_NO_CONTENT, responses=_owned
)
async def evaluation_revoke_share(user: CurrentUser, session_id: UUID, svc: Evaluation) -> None:
    """Revoke the share link."""
    await svc.revoke_share(user.user_id, SessionId(session_id))


@router.get("/share/{token}", responses=problem_responses(404, 429))
@limiter.limit(_share_views_limit, key_func=get_remote_address)  # public: never key on a token
async def evaluation_get_shared_report(
    request: Request, token: str, svc: Evaluation
) -> SharedReportResponse:
    """Read-only shared report (*public*, rate-limited, no PII beyond first name)."""
    view = await svc.get_shared_report(token)
    return _as(SharedReportResponse, view)
