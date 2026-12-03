"""corpus routes: community contributions + admin review queue + question bank CRUD."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from mockos.modules.corpus.api.schemas import (
    AdminContribution,
    AdminContributionPage,
    ContributionAssessment,
    ContributionCreateRequest,
    ContributionDecisionRequest,
    ContributionPage,
    ContributionResponse,
    Question,
    QuestionCreateRequest,
    QuestionPage,
    QuestionUpdateRequest,
)
from mockos.modules.corpus.application.services import CorpusService
from mockos.modules.corpus.application.views import (
    ContributionView,
    QuestionInput,
    QuestionView,
)
from mockos.shared.auth import AdminUser, CurrentUser
from mockos.shared.config import get_settings
from mockos.shared.di import service
from mockos.shared.errors import problem_responses
from mockos.shared.ratelimit import limiter
from mockos.shared.types import ContributionStatus, UserId

router = APIRouter(tags=["corpus"], responses=problem_responses(401, 422, 501))
_admin = problem_responses(403)
_admin_item = problem_responses(403, 404)
Limit = Annotated[int, Query(ge=1, le=100)]
Svc = Annotated[CorpusService, Depends(service(CorpusService))]


def _contribution_limit() -> str:
    return get_settings().RATE_LIMIT_CONTRIBUTIONS


def _to_contribution(c: ContributionView) -> ContributionResponse:
    return ContributionResponse(
        contribution_id=c.id,
        status=c.status,
        gift_code=c.gift_code,
        feedback=c.assessment.feedback if c.assessment is not None else None,
        company_slug=c.company_slug,
        round_type=c.round_type,
        created_at=c.created_at,
    )


def _to_admin_contribution(c: ContributionView) -> AdminContribution:
    assessment = (
        ContributionAssessment.model_validate(c.assessment.model_dump(mode="json"))
        if c.assessment is not None
        else None
    )
    return AdminContribution(
        contribution_id=c.id,
        status=c.status,
        company_slug=c.company_slug,
        round_type=c.round_type,
        raw_text=c.raw_text,
        assessment=assessment,
        created_at=c.created_at,
        reviewed_at=c.reviewed_at,
    )


def _to_question(q: QuestionView) -> Question:
    return Question.model_validate(q.model_dump())


def _question_input(body: QuestionCreateRequest | QuestionUpdateRequest) -> QuestionInput:
    return QuestionInput.model_validate(body.model_dump())


@router.post(
    "/contributions", status_code=status.HTTP_201_CREATED, responses=problem_responses(429)
)
@limiter.limit(_contribution_limit)
async def corpus_create_contribution(
    request: Request, user: CurrentUser, body: ContributionCreateRequest, svc: Svc
) -> ContributionResponse:
    """Submit remembered interview questions; quality gate decides (FR-CORP-4)."""
    record = await svc.submit_contribution(
        UserId(user.user_id), body.company_slug, body.round_type, body.raw_text
    )
    return _to_contribution(record)


@router.get("/contributions")
async def corpus_list_contributions(
    user: CurrentUser, svc: Svc, limit: Limit = 20, cursor: str | None = None
) -> ContributionPage:
    """Own contributions."""
    rows, next_cursor = await svc.list_own_contributions(UserId(user.user_id), cursor, limit)
    return ContributionPage(items=[_to_contribution(r) for r in rows], next_cursor=next_cursor)


@router.get("/admin/contributions", responses=_admin)
async def corpus_list_review_contributions(
    admin: AdminUser,
    svc: Svc,
    status_filter: Annotated[ContributionStatus, Query(alias="status")] = (
        ContributionStatus.NEEDS_REVIEW
    ),
    limit: Limit = 20,
    cursor: str | None = None,
) -> AdminContributionPage:
    """Admin review queue (FR-ADM-1)."""
    rows, next_cursor = await svc.list_review_queue(status_filter, cursor, limit)
    return AdminContributionPage(
        items=[_to_admin_contribution(r) for r in rows], next_cursor=next_cursor
    )


@router.post("/admin/contributions/{contribution_id}/decision", responses=_admin_item)
async def corpus_decide_contribution(
    admin: AdminUser, svc: Svc, contribution_id: UUID, body: ContributionDecisionRequest
) -> AdminContribution:
    """Admin: accept/reject a contribution."""
    record = await svc.decide_contribution(UserId(admin.user_id), contribution_id, body.decision)
    return _to_admin_contribution(record)


@router.get("/admin/questions", responses=_admin)
async def corpus_list_questions(
    admin: AdminUser,
    svc: Svc,
    company_slug: str | None = None,
    round_type: str | None = None,
    limit: Limit = 20,
    cursor: str | None = None,
) -> QuestionPage:
    """Admin: question bank listing."""
    rows, next_cursor = await svc.list_questions(company_slug, round_type, cursor, limit)
    return QuestionPage(items=[_to_question(q) for q in rows], next_cursor=next_cursor)


@router.post("/admin/questions", status_code=status.HTTP_201_CREATED, responses=_admin)
async def corpus_create_question(
    admin: AdminUser, svc: Svc, body: QuestionCreateRequest
) -> Question:
    """Admin: create a curated question (embedded on write)."""
    return _to_question(await svc.create_question(_question_input(body)))


@router.get("/admin/questions/{question_id}", responses=_admin_item)
async def corpus_get_question(admin: AdminUser, svc: Svc, question_id: UUID) -> Question:
    """Admin: one question."""
    return _to_question(await svc.get_question(question_id))


@router.put("/admin/questions/{question_id}", responses=_admin_item)
async def corpus_update_question(
    admin: AdminUser, svc: Svc, question_id: UUID, body: QuestionUpdateRequest
) -> Question:
    """Admin: edit a question bank entry."""
    return _to_question(await svc.update_question(question_id, _question_input(body)))


@router.delete(
    "/admin/questions/{question_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_admin_item,
)
async def corpus_delete_question(admin: AdminUser, svc: Svc, question_id: UUID) -> None:
    """Admin: delete a question."""
    await svc.delete_question(question_id)
