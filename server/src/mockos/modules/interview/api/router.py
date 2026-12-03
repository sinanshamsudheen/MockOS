"""interview routes: modes, session lifecycle, transcript, admin latency/capacity."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from mockos.modules.interview.api.schemas import (
    ActiveSessionCount,
    CreateSessionRequest,
    CreateSessionResponse,
    LatencyStatsResponse,
    ModesResponse,
    ResumeSessionResponse,
    SessionDetail,
    SessionPage,
    TranscriptResponse,
)
from mockos.modules.interview.application.services import InterviewService
from mockos.shared.auth import AdminUser, CurrentUser
from mockos.shared.config import get_settings
from mockos.shared.di import service
from mockos.shared.errors import problem_responses
from mockos.shared.ratelimit import limiter
from mockos.shared.types import SessionId

Svc = Annotated[InterviewService, Depends(service(InterviewService))]

router = APIRouter(tags=["interview"], responses=problem_responses(422, 501))

Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/modes")
async def interview_list_modes(svc: Svc) -> ModesResponse:
    """Available modes, companies, branches, durations (*public*)."""
    return ModesResponse.model_validate((await svc.list_modes()).model_dump())


def _session_create_limit() -> str:
    """slowapi applies the decorator at import, so read the limit lazily (SECURITY.md §3)."""
    return get_settings().RATE_LIMIT_SESSIONS


@router.post(
    "/sessions",
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 403, 409, 503),
)
@limiter.limit(_session_create_limit)
async def interview_create_session(
    request: Request, user: CurrentUser, body: CreateSessionRequest, svc: Svc
) -> CreateSessionResponse:
    """Create a session. Errors: ``capacity_full`` (503), ``session_already_active`` (409),
    ``access_expired`` (403), ``daily_limit_reached`` (429)."""
    dto = await svc.create_session(
        user.user_id,
        mode=body.mode,
        branch=body.branch,
        company_slug=body.company_slug,
        focus_topic=body.focus_topic,
    )
    return CreateSessionResponse.model_validate(dto.model_dump())


@router.post("/sessions/{session_id}/end", responses=problem_responses(401, 404, 409))
async def interview_end_session(user: CurrentUser, session_id: UUID, svc: Svc) -> SessionDetail:
    """End session gracefully; triggers report generation."""
    dto = await svc.end_owned_session(user.user_id, SessionId(session_id))
    return SessionDetail.model_validate(dto.model_dump())


@router.post("/sessions/{session_id}/resume", responses=problem_responses(401, 404, 409, 503))
async def interview_resume_session(
    user: CurrentUser, session_id: UUID, svc: Svc
) -> ResumeSessionResponse:
    """Resume an ``interrupted`` session from its last checkpoint."""
    dto = await svc.resume_session(user.user_id, SessionId(session_id))
    return ResumeSessionResponse.model_validate(dto.model_dump())


@router.get("/sessions", responses=problem_responses(401))
async def interview_list_sessions(
    user: CurrentUser, svc: Svc, limit: Limit = 20, cursor: str | None = None
) -> SessionPage:
    """List own sessions (keyset paginated)."""
    dto = await svc.list_sessions(user.user_id, limit, cursor)
    return SessionPage.model_validate(dto.model_dump())


@router.get("/sessions/{session_id}", responses=problem_responses(401, 404))
async def interview_get_session(user: CurrentUser, session_id: UUID, svc: Svc) -> SessionDetail:
    """Session detail (status, mode, timings)."""
    dto = await svc.get_session(user.user_id, SessionId(session_id))
    return SessionDetail.model_validate(dto.model_dump())


@router.get("/sessions/{session_id}/transcript", responses=problem_responses(401, 404, 409))
async def interview_get_transcript(
    user: CurrentUser, session_id: UUID, svc: Svc
) -> TranscriptResponse:
    """Full transcript (post-session)."""
    dto = await svc.get_transcript(user.user_id, SessionId(session_id))
    return TranscriptResponse.model_validate(dto.model_dump())


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=problem_responses(401, 404, 409),
)
async def interview_delete_session(user: CurrentUser, session_id: UUID, svc: Svc) -> None:
    """Delete session and derived data."""
    await svc.delete_session(user.user_id, SessionId(session_id))


@router.get("/admin/latency", responses=problem_responses(401, 403))
async def interview_get_latency_stats(
    admin: AdminUser, svc: Svc, limit: Limit = 50
) -> LatencyStatsResponse:
    """Aggregated latency stats (admin)."""
    dto = await svc.latency_stats(limit)
    return LatencyStatsResponse.model_validate(dto.model_dump())


@router.get("/admin/sessions/active-count", responses=problem_responses(401, 403))
async def interview_get_active_session_count(admin: AdminUser, svc: Svc) -> ActiveSessionCount:
    """Active live sessions vs capacity (admin; used by the deploy job)."""
    dto = await svc.capacity_status()
    return ActiveSessionCount.model_validate(dto.model_dump())
