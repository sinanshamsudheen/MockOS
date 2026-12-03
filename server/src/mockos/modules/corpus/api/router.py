"""corpus routes: community contributions + admin review queue + question bank CRUD."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from mockos.modules.corpus.api.schemas import (
    AdminContribution,
    AdminContributionPage,
    ContributionCreateRequest,
    ContributionDecisionRequest,
    ContributionPage,
    ContributionResponse,
    Question,
    QuestionCreateRequest,
    QuestionPage,
    QuestionUpdateRequest,
)
from mockos.shared.auth import AdminUser, CurrentUser
from mockos.shared.errors import NotImplementedYetError, problem_responses
from mockos.shared.types import ContributionStatus

router = APIRouter(tags=["corpus"], responses=problem_responses(401, 422, 501))
_admin = problem_responses(403)
_admin_item = problem_responses(403, 404)
Limit = Annotated[int, Query(ge=1, le=100)]


@router.post(
    "/contributions", status_code=status.HTTP_201_CREATED, responses=problem_responses(429)
)
async def corpus_create_contribution(
    user: CurrentUser, body: ContributionCreateRequest
) -> ContributionResponse:
    """Submit remembered interview questions; quality gate decides (FR-CORP-4)."""
    raise NotImplementedYetError


@router.get("/contributions")
async def corpus_list_contributions(
    user: CurrentUser, limit: Limit = 20, cursor: str | None = None
) -> ContributionPage:
    """Own contributions."""
    raise NotImplementedYetError


@router.get("/admin/contributions", responses=_admin)
async def corpus_list_review_contributions(
    admin: AdminUser,
    status_filter: Annotated[ContributionStatus, Query(alias="status")] = (
        ContributionStatus.NEEDS_REVIEW
    ),
    limit: Limit = 20,
    cursor: str | None = None,
) -> AdminContributionPage:
    """Admin review queue (FR-ADM-1)."""
    raise NotImplementedYetError


@router.post("/admin/contributions/{contribution_id}/decision", responses=_admin_item)
async def corpus_decide_contribution(
    admin: AdminUser, contribution_id: UUID, body: ContributionDecisionRequest
) -> AdminContribution:
    """Admin: accept/reject a contribution."""
    raise NotImplementedYetError


@router.get("/admin/questions", responses=_admin)
async def corpus_list_questions(
    admin: AdminUser,
    company_slug: str | None = None,
    round_type: str | None = None,
    limit: Limit = 20,
    cursor: str | None = None,
) -> QuestionPage:
    """Admin: question bank listing."""
    raise NotImplementedYetError


@router.post("/admin/questions", status_code=status.HTTP_201_CREATED, responses=_admin)
async def corpus_create_question(admin: AdminUser, body: QuestionCreateRequest) -> Question:
    """Admin: create a curated question (embedded on write)."""
    raise NotImplementedYetError


@router.get("/admin/questions/{question_id}", responses=_admin_item)
async def corpus_get_question(admin: AdminUser, question_id: UUID) -> Question:
    """Admin: one question."""
    raise NotImplementedYetError


@router.put("/admin/questions/{question_id}", responses=_admin_item)
async def corpus_update_question(
    admin: AdminUser, question_id: UUID, body: QuestionUpdateRequest
) -> Question:
    """Admin: edit a question bank entry."""
    raise NotImplementedYetError


@router.delete(
    "/admin/questions/{question_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_admin_item,
)
async def corpus_delete_question(admin: AdminUser, question_id: UUID) -> None:
    """Admin: delete a question."""
    raise NotImplementedYetError
