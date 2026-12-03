"""corpus ports. ``GiftCodeIssuer`` is implemented in ``bootstrap.py`` over
``identity.public`` (corpus may only import ``agents``)."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from mockos.modules.agents.application.public import (
    ContributionAssessmentResult,
    ScrubbedText,
)
from mockos.modules.corpus.domain.curated import CompanyData
from mockos.modules.corpus.domain.models import (
    ContributionRecord,
    QuestionDraft,
    QuestionRecord,
    QuestionScope,
    RetrievalCriteria,
    SessionDerivedDraft,
)
from mockos.shared.types import ContributionStatus, UserId


class GiftCodeIssuer(Protocol):
    async def issue(self, issuer_id: UserId, contribution_id: UUID) -> str: ...


class Embedder(Protocol):
    """Returns one vector per input text, in input order (``EMBEDDING_DIMENSIONS`` wide)."""

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class AgentsPort(Protocol):
    """The two agents facade calls corpus makes (structural subset of ``AgentsFacade``)."""

    async def assess_contribution(
        self, raw_text: str, company_hint: str | None, round_hint: str | None
    ) -> ContributionAssessmentResult: ...

    async def scrub_pii(self, text: str) -> ScrubbedText: ...


Cursor = tuple[datetime, UUID]


class CompanyRepository(Protocol):
    async def upsert_many(self, companies: Sequence[CompanyData]) -> None: ...

    async def get(self, slug: str) -> CompanyData | None: ...

    async def list_all(self) -> list[CompanyData]: ...

    async def existing_slugs(self, slugs: Collection[str]) -> set[str]: ...

    async def slugs_sharing_tracks(self, tracks: Collection[str]) -> list[str]: ...


class QuestionRepository(Protocol):
    async def add(self, draft: QuestionDraft, embedding: Sequence[float]) -> QuestionRecord: ...

    async def get(self, question_id: UUID) -> QuestionRecord | None: ...

    async def update(
        self, question_id: UUID, draft: QuestionDraft, embedding: Sequence[float] | None
    ) -> QuestionRecord | None:
        """``embedding=None`` keeps the stored vector (prompt unchanged)."""
        ...

    async def delete(self, question_id: UUID) -> bool: ...

    async def nearest(
        self, company_slug: str | None, round_type: str, embedding: Sequence[float]
    ) -> tuple[QuestionRecord, float] | None:
        """Closest question in the same company and round, with its cosine similarity."""
        ...

    async def bump_frequency(self, question_id: UUID) -> None: ...

    async def count_in_scope(self, scope: QuestionScope, round_type: str) -> int: ...

    async def search(self, criteria: RetrievalCriteria) -> list[QuestionRecord]: ...

    async def list_page(
        self, company_slug: str | None, round_type: str | None, cursor: Cursor | None, limit: int
    ) -> list[QuestionRecord]: ...

    async def mark_asked(self, user_id: UUID, question_ids: Sequence[UUID]) -> None: ...


class ContributionRepository(Protocol):
    async def create(
        self,
        user_id: UserId | None,
        company_slug: str | None,
        round_type: str | None,
        raw_text: str,
    ) -> ContributionRecord: ...

    async def get(self, contribution_id: UUID) -> ContributionRecord | None: ...

    async def save(self, record: ContributionRecord) -> ContributionRecord: ...

    async def list_for_user(
        self, user_id: UserId, cursor: Cursor | None, limit: int
    ) -> list[ContributionRecord]: ...

    async def list_by_status(
        self, status: ContributionStatus, cursor: Cursor | None, limit: int
    ) -> list[ContributionRecord]: ...


class SessionDerivedRepository(Protocol):
    async def add(self, draft: SessionDerivedDraft) -> None: ...
