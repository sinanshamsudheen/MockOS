"""code_exec routes: problem, run (visible samples), submit (hidden tests), languages."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from mockos.modules.code_exec.api.schemas import (
    CodeRequest,
    LanguageInfo,
    LanguagesResponse,
    ProblemResponse,
    SubmissionResponse,
)
from mockos.modules.code_exec.application.services import CodeExecService
from mockos.shared.auth import CurrentUser
from mockos.shared.config import get_settings
from mockos.shared.di import service
from mockos.shared.errors import problem_responses
from mockos.shared.ratelimit import limiter
from mockos.shared.types import SessionId, UserId

router = APIRouter(tags=["code_exec"], responses=problem_responses(422, 501))
_session_errors = problem_responses(401, 404, 409, 429)
Svc = Annotated[CodeExecService, Depends(service(CodeExecService))]


def _code_run_limit() -> str:
    """slowapi reads the limit lazily so Settings can change it (SECURITY.md §3)."""
    return get_settings().RATE_LIMIT_CODE


#: run and submit share one bucket per user: both execute code, so both count toward the limit.
_CODE_SHARED_SCOPE = "code_exec"


@router.get("/sessions/{session_id}/problem", responses=_session_errors)
async def code_exec_get_problem(user: CurrentUser, session_id: UUID, svc: Svc) -> ProblemResponse:
    """Current problem (statement, starter code, visible samples)."""
    view = await svc.get_problem(UserId(user.user_id), SessionId(session_id))
    return ProblemResponse.model_validate(view, from_attributes=True)


@router.post("/sessions/{session_id}/code/run", responses=_session_errors)
@limiter.shared_limit(_code_run_limit, scope=_CODE_SHARED_SCOPE)
async def code_exec_run_code(
    request: Request, user: CurrentUser, session_id: UUID, body: CodeRequest, svc: Svc
) -> SubmissionResponse:
    """Run against visible sample tests (FR-CODE-3)."""
    view = await svc.run(UserId(user.user_id), SessionId(session_id), body.language, body.source)
    return SubmissionResponse.model_validate(view, from_attributes=True)


@router.post("/sessions/{session_id}/code/submit", responses=_session_errors)
@limiter.shared_limit(_code_run_limit, scope=_CODE_SHARED_SCOPE)
async def code_exec_submit_code(
    request: Request, user: CurrentUser, session_id: UUID, body: CodeRequest, svc: Svc
) -> SubmissionResponse:
    """Submit against hidden tests; the result is injected into the interview (FR-CODE-4)."""
    view = await svc.submit(UserId(user.user_id), SessionId(session_id), body.language, body.source)
    return SubmissionResponse.model_validate(view, from_attributes=True)


@router.get("/submissions/{submission_id}", responses=problem_responses(401, 404))
async def code_exec_get_submission(
    user: CurrentUser, submission_id: UUID, svc: Svc
) -> SubmissionResponse:
    """Submission status/result (poll after a ``queued`` response)."""
    view = await svc.get_submission(UserId(user.user_id), submission_id)
    return SubmissionResponse.model_validate(view, from_attributes=True)


@router.get("/languages")
async def code_exec_list_languages(svc: Svc) -> LanguagesResponse:
    """Supported languages + versions (*public*)."""
    view = await svc.list_languages()
    return LanguagesResponse(
        languages=[
            LanguageInfo.model_validate(lang, from_attributes=True) for lang in view.languages
        ]
    )
