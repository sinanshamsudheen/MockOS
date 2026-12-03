"""Records and inputs exchanged with the api layer. The api maps them to its own schemas (api
never imports domain). Records are re-exported from the domain value objects."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.corpus.domain.curated import CompanyData
from mockos.modules.corpus.domain.models import AssessmentData, ContributionRecord, QuestionRecord
from mockos.shared.types import Branch, Difficulty

QuestionView = QuestionRecord
ContributionView = ContributionRecord
AssessmentView = AssessmentData
CompanyView = CompanyData


class QuestionInput(BaseModel):
    """Admin create/replace payload. Company and round are normalised by the service."""

    model_config = ConfigDict(frozen=True)

    company_slug: str | None = Field(default=None, max_length=64)
    branch: Branch | None = None
    round_type: str = Field(min_length=1, max_length=40)
    topic: str = Field(min_length=1, max_length=120)
    difficulty: Difficulty
    prompt: str = Field(min_length=5, max_length=4000)
    reference_notes: str | None = Field(default=None, max_length=4000)
    verified: bool = False
    year: int | None = Field(default=None, ge=2000, le=2100)
