"""interview routes: modes, session lifecycle, transcript, admin latency/capacity."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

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
from mockos.shared.auth import AdminUser, CurrentUser
from mockos.shared.errors import NotImplementedYetError, problem_responses

router = APIRouter(tags=["interview"], responses=problem_responses(422, 501))

Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/modes")
async def interview_list_modes() -> ModesResponse:
    """Available modes, companies, branches, durations (*public*)."""
    raise NotImplementedYetError


@router.post(
    "/sessions",
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 403, 409, 503),
)
async def interview_create_session(
    user: CurrentUser, body: CreateSessionRequest
) -> CreateSessionResponse:
    """Create a session. Errors: ``capacity_full`` (503), ``session_already_active`` (409),
    ``access_expired`` (403), ``daily_limit_reached`` (429)."""
    raise NotImplementedYetError


@router.post("/sessions/{session_id}/end", responses=problem_responses(401, 404, 409))
async def interview_end_session(user: CurrentUser, session_id: UUID) -> SessionDetail:
    """End session gracefully; triggers report generation."""
    raise NotImplementedYetError


@router.post("/sessions/{session_id}/resume", responses=problem_responses(401, 404, 409, 503))
async def interview_resume_session(user: CurrentUser, session_id: UUID) -> ResumeSessionResponse:
    """Resume an ``interrupted`` session from its last checkpoint."""
    raise NotImplementedYetError


@router.get("/sessions", responses=problem_responses(401))
async def interview_list_sessions(
    user: CurrentUser, limit: Limit = 20, cursor: str | None = None
) -> SessionPage:
    """List own sessions (keyset paginated)."""
    raise NotImplementedYetError


@router.get("/sessions/{session_id}", responses=problem_responses(401, 404))
async def interview_get_session(user: CurrentUser, session_id: UUID) -> SessionDetail:
    """Session detail (status, mode, timings)."""
    raise NotImplementedYetError


@router.get("/sessions/{session_id}/transcript", responses=problem_responses(401, 404, 409))
async def interview_get_transcript(user: CurrentUser, session_id: UUID) -> TranscriptResponse:
    """Full transcript (post-session)."""
    raise NotImplementedYetError


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=problem_responses(401, 404, 409),
)
async def interview_delete_session(user: CurrentUser, session_id: UUID) -> None:
    """Delete session and derived data."""
    raise NotImplementedYetError


@router.get("/admin/latency", responses=problem_responses(401, 403))
async def interview_get_latency_stats(admin: AdminUser, limit: Limit = 50) -> LatencyStatsResponse:
    """Aggregated latency stats (admin)."""
    raise NotImplementedYetError


@router.get("/admin/sessions/active-count", responses=problem_responses(401, 403))
async def interview_get_active_session_count(admin: AdminUser) -> ActiveSessionCount:
    """Active live sessions vs capacity (admin; used by the deploy job)."""
    raise NotImplementedYetError
