"""evaluation routes: X-Ray report, Ghost Mode, share links."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request, status

from mockos.modules.evaluation.api.schemas import (
    GhostResponse,
    ReportResponse,
    SharedReportResponse,
    ShareResponse,
)
from mockos.shared.auth import CurrentUser
from mockos.shared.errors import NotImplementedYetError, problem_responses

router = APIRouter(tags=["evaluation"], responses=problem_responses(422, 501))
_owned = problem_responses(401, 404)


@router.get("/reports/{session_id}", responses=_owned)
async def evaluation_get_report(user: CurrentUser, session_id: UUID) -> ReportResponse:
    """X-Ray report; poll until ``status == ready`` (FR-XRAY-5)."""
    raise NotImplementedYetError


@router.get("/reports/{session_id}/ghost", responses=_owned)
async def evaluation_get_ghost(user: CurrentUser, session_id: UUID) -> GhostResponse:
    """Transcript + thought events for Ghost Mode (FR-GHOST-1..3)."""
    raise NotImplementedYetError


@router.post(
    "/reports/{session_id}/share",
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 404, 409),
)
async def evaluation_create_share(user: CurrentUser, session_id: UUID) -> ShareResponse:
    """Create (or return) the opt-in share link (FR-XRAY-6)."""
    raise NotImplementedYetError


@router.delete(
    "/reports/{session_id}/share", status_code=status.HTTP_204_NO_CONTENT, responses=_owned
)
async def evaluation_revoke_share(user: CurrentUser, session_id: UUID) -> None:
    """Revoke the share link."""
    raise NotImplementedYetError


@router.get("/share/{token}", responses=problem_responses(404, 429))
async def evaluation_get_shared_report(request: Request, token: str) -> SharedReportResponse:
    """Read-only shared report (*public*, rate-limited, no PII beyond first name)."""
    raise NotImplementedYetError
