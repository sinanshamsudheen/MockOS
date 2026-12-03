"""Corpus value objects shared by persistence, application and domain rules."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import Branch, ContributionStatus, Difficulty, SourceKind


class _Value(BaseModel):
    model_config = ConfigDict(frozen=True)


class QuestionDraft(_Value):
    company_slug: str | None
    branch: Branch | None
    round_type: str
    topic: str
    difficulty: Difficulty
    prompt: str
    reference_notes: str | None = None
    source: SourceKind
    verified: bool = False
    year: int | None = None


class QuestionRecord(QuestionDraft):
    id: UUID
    frequency: int
    created_at: datetime


class QuestionScope(_Value):
    """Company filter. ``company_slugs`` are matched exactly; ``include_generic`` adds NULLs."""

    company_slugs: tuple[str, ...] = ()
    include_generic: bool = False


class RetrievalCriteria(_Value):
    scope: QuestionScope | None  # None = any company
    branch: Branch | None
    round_type: str
    difficulties: tuple[Difficulty, ...]
    exclude_ids: tuple[UUID, ...] = ()
    not_asked_by: UUID | None = None
    asked_since: datetime | None = None
    hint_vector: tuple[float, ...] | None = None
    limit: int = Field(ge=1, le=50)


class AssessmentData(_Value):
    completeness: float = Field(ge=0, le=1)
    specificity: float = Field(ge=0, le=1)
    company_slug: str | None = None
    round_type: str | None = None
    questions: tuple[str, ...] = ()
    feedback: str | None = None


class ContributionRecord(_Value):
    id: UUID
    user_id: UUID | None
    company_slug: str | None
    round_type: str | None
    raw_text: str
    assessment: AssessmentData | None
    status: ContributionStatus
    gift_code: str | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    created_at: datetime


class ScrubbedQA(_Value):
    question: str
    answer: str
    quality: float | None = None
    round_type: str | None = None


class SessionDerivedDraft(_Value):
    source_ref: UUID
    company_slug: str | None
    branch: Branch | None
    scrubbed_qa: tuple[ScrubbedQA, ...]
    verified: bool


class IngestStats(_Value):
    inserted: int = 0
    merged: int = 0
