"""corpus public facade: the ONLY thing other modules may import from corpus."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import AgentId, Branch, Difficulty, Phase, UserId


class _Dto(BaseModel):
    model_config = ConfigDict(frozen=True)


class PhasePlanItem(_Dto):
    phase: Phase
    minutes: int
    owner: AgentId


class CompanyProfile(_Dto):
    """Structured company profile (``corpus.companies.profile``; RAG.md §1.3)."""

    difficulty: Difficulty = Difficulty.MEDIUM
    phase_plan: list[PhasePlanItem] = Field(default_factory=list)
    round_types: list[str] = Field(default_factory=list)
    radar_baseline: dict[str, float] = Field(default_factory=dict)
    behavioral_framework: str | None = None
    branches: list[Branch] = Field(default_factory=list)


class Company(_Dto):
    slug: str
    name: str
    tracks: list[str]
    profile: CompanyProfile


class RetrievalQuery(_Dto):
    user_id: UserId | None = None  # excludes questions asked in the last 30 days
    company_slug: str | None
    branch: Branch | None
    round_type: str
    difficulty_min: Difficulty = Difficulty.EASY
    difficulty_max: Difficulty = Difficulty.HARD
    topic_hint: str | None = None
    exclude_ids: list[UUID] = Field(default_factory=list)
    k: int = Field(default=5, ge=1, le=20)


class QuestionCandidate(_Dto):
    id: UUID
    prompt: str
    topic: str
    round_type: str
    difficulty: Difficulty
    reference_notes: str | None
    verified: bool


class QAPair(_Dto):
    question: str
    answer: str
    quality: float | None = None
    round_type: str | None = None  # e.g. dsa / hr / system_design (from the interview phase)


class SessionIngestRequest(_Dto):
    """Consented session (``corpus_eligible``) Q/A pairs. Corpus PII-scrubs before storage
    and stores a random ``source_ref`` — never the session id (DATABASE.md §6)."""

    company_slug: str | None
    branch: Branch | None
    qa_pairs: list[QAPair]
    verified: bool  # user's placed_company matched the session company at ingestion time


class CorpusFacade(Protocol):
    async def list_companies(self) -> list[Company]: ...

    async def get_company(self, slug: str) -> Company | None: ...

    async def retrieve_questions(self, query: RetrievalQuery) -> list[QuestionCandidate]: ...

    async def mark_questions_asked(self, user_id: UserId, question_ids: list[UUID]) -> None: ...

    async def ingest_session(self, request: SessionIngestRequest) -> None: ...
