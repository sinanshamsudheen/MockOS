"""code_exec routes: problem, run (visible samples), submit (hidden tests), languages."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter

from mockos.modules.code_exec.api.schemas import (
    CodeRequest,
    LanguagesResponse,
    ProblemResponse,
    SubmissionResponse,
)
from mockos.shared.auth import CurrentUser
from mockos.shared.errors import NotImplementedYetError, problem_responses

router = APIRouter(tags=["code_exec"], responses=problem_responses(422, 501))
_session_errors = problem_responses(401, 404, 409, 429)


@router.get("/sessions/{session_id}/problem", responses=_session_errors)
async def code_exec_get_problem(user: CurrentUser, session_id: UUID) -> ProblemResponse:
    """Current problem (statement, starter code, visible samples)."""
    raise NotImplementedYetError


@router.post("/sessions/{session_id}/code/run", responses=_session_errors)
async def code_exec_run_code(
    user: CurrentUser, session_id: UUID, body: CodeRequest
) -> SubmissionResponse:
    """Run against visible sample tests (FR-CODE-3)."""
    raise NotImplementedYetError


@router.post("/sessions/{session_id}/code/submit", responses=_session_errors)
async def code_exec_submit_code(
    user: CurrentUser, session_id: UUID, body: CodeRequest
) -> SubmissionResponse:
    """Submit against hidden tests; the result is injected into the interview (FR-CODE-4)."""
    raise NotImplementedYetError


@router.get("/submissions/{submission_id}", responses=problem_responses(401, 404))
async def code_exec_get_submission(user: CurrentUser, submission_id: UUID) -> SubmissionResponse:
    """Submission status/result (poll after a ``queued`` response)."""
    raise NotImplementedYetError


@router.get("/languages")
async def code_exec_list_languages() -> LanguagesResponse:
    """Supported languages + versions (*public*)."""
    raise NotImplementedYetError
