"""corpus HTTP schemas: contributions, admin review, question bank (API.md §2 corpus)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import Branch, ContributionStatus, Difficulty, SourceKind


class _Schema(BaseModel):
    model_config = ConfigDict(frozen=True)


class ContributionCreateRequest(_Schema):
    company_slug: str = Field(min_length=1, max_length=64)
    round_type: str = Field(min_length=1, max_length=40)
    raw_text: str = Field(min_length=20, max_length=20_000)


class ContributionResponse(_Schema):
    contribution_id: UUID
    status: ContributionStatus
    gift_code: str | None
    feedback: str | None
    company_slug: str | None
    round_type: str | None
    created_at: datetime


class ContributionPage(_Schema):
    items: list[ContributionResponse]
    next_cursor: str | None


class ContributionAssessment(_Schema):
    completeness: float = Field(ge=0, le=1)
    specificity: float = Field(ge=0, le=1)
    company_slug: str | None
    round_type: str | None
    questions: list[str]
    feedback: str | None


class AdminContribution(_Schema):
    contribution_id: UUID
    status: ContributionStatus
    company_slug: str | None
    round_type: str | None
    raw_text: str
    assessment: ContributionAssessment | None
    created_at: datetime
    reviewed_at: datetime | None


class AdminContributionPage(_Schema):
    items: list[AdminContribution]
    next_cursor: str | None


class ContributionDecisionRequest(_Schema):
    decision: Literal["accept", "reject"]
    note: str | None = Field(default=None, max_length=1000)


class Question(_Schema):
    id: UUID
    company_slug: str | None
    branch: Branch | None
    round_type: str
    topic: str
    difficulty: Difficulty
    prompt: str
    reference_notes: str | None
    source: SourceKind
    verified: bool
    year: int | None
    frequency: int
    created_at: datetime


class QuestionPage(_Schema):
    items: list[Question]
    next_cursor: str | None


class QuestionCreateRequest(_Schema):
    company_slug: str | None = Field(default=None, max_length=64)
    branch: Branch | None = None
    round_type: str = Field(min_length=1, max_length=40)
    topic: str = Field(min_length=1, max_length=120)
    difficulty: Difficulty
    prompt: str = Field(min_length=5, max_length=4000)
    reference_notes: str | None = Field(default=None, max_length=4000)
    verified: bool = False
    year: int | None = Field(default=None, ge=2000, le=2100)


class QuestionUpdateRequest(_Schema):
    """Full replacement of editable fields (PUT). Re-embeds when ``prompt`` changes."""

    company_slug: str | None = Field(default=None, max_length=64)
    branch: Branch | None = None
    round_type: str = Field(min_length=1, max_length=40)
    topic: str = Field(min_length=1, max_length=120)
    difficulty: Difficulty
    prompt: str = Field(min_length=5, max_length=4000)
    reference_notes: str | None = Field(default=None, max_length=4000)
    verified: bool = False
    year: int | None = Field(default=None, ge=2000, le=2100)
