"""In-memory doubles for the corpus application tests. Behaviour mirrors the SQL repositories
closely enough to test use cases; SQL specifics are covered by integration tests."""

from __future__ import annotations

import hashlib
import math
import random
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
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
from mockos.shared.types import ContributionStatus, UserId, new_id

DIMS = 1536


def vector_for(text: str) -> list[float]:
    """Deterministic unit vector seeded by the text: identical text -> identical vector
    (similarity 1); distinct texts are near-orthogonal in 1536 dimensions."""
    rng = random.Random(hashlib.sha256(text.encode()).digest())
    v = [rng.gauss(0.0, 1.0) for _ in range(DIMS)]
    norm = math.sqrt(sum(x * x for x in v))
    return [x / norm for x in v]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


@dataclass
class FakeEmbedder:
    batch_sizes: list[int] = field(default_factory=list)
    calls: int = 0

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls += 1
        self.batch_sizes.append(len(texts))
        return [vector_for(t) for t in texts]


@dataclass
class FakeAgents:
    scrub_map: dict[str, str] = field(default_factory=dict)
    assessment: ContributionAssessmentResult | None = None
    fail_assess: bool = False
    fail_scrub: bool = False
    scrub_calls: list[str] = field(default_factory=list)

    async def scrub_pii(self, text: str) -> ScrubbedText:
        self.scrub_calls.append(text)
        if self.fail_scrub:
            raise RuntimeError("scrubber unavailable")
        out = text
        for needle, repl in self.scrub_map.items():
            out = out.replace(needle, repl)
        return ScrubbedText(text=out)

    async def assess_contribution(
        self, raw_text: str, company_hint: str | None, round_hint: str | None
    ) -> ContributionAssessmentResult:
        if self.fail_assess:
            raise RuntimeError("llm down")
        assert self.assessment is not None
        return self.assessment


@dataclass
class FakeGifts:
    issued: list[tuple[UserId, UUID]] = field(default_factory=list)
    fail: bool = False

    async def issue(self, issuer_id: UserId, contribution_id: UUID) -> str:
        if self.fail:
            raise RuntimeError("identity down")
        self.issued.append((issuer_id, contribution_id))
        return f"GIFT{len(self.issued):06d}"


def _now() -> datetime:
    return datetime(2026, 12, 3, tzinfo=UTC)


@dataclass
class MemCompanies:
    rows: dict[str, CompanyData] = field(default_factory=dict)

    async def upsert_many(self, companies: Sequence[CompanyData]) -> None:
        for c in companies:
            self.rows[c.slug] = c

    async def get(self, slug: str) -> CompanyData | None:
        return self.rows.get(slug)

    async def list_all(self) -> list[CompanyData]:
        return sorted(self.rows.values(), key=lambda c: c.slug)

    async def existing_slugs(self, slugs: Collection[str]) -> set[str]:
        return {s for s in slugs if s in self.rows}

    async def slugs_sharing_tracks(self, tracks: Collection[str]) -> list[str]:
        wanted = set(tracks)
        return sorted(c.slug for c in self.rows.values() if wanted & set(c.tracks))


@dataclass
class MemQuestions:
    rows: dict[UUID, tuple[QuestionRecord, list[float]]] = field(default_factory=dict)
    exposures: set[tuple[UUID, UUID]] = field(default_factory=set)
    asked_at: dict[tuple[UUID, UUID], datetime] = field(default_factory=dict)

    def _record(self, draft: QuestionDraft, qid: UUID, freq: int = 1) -> QuestionRecord:
        return QuestionRecord(**draft.model_dump(), id=qid, frequency=freq, created_at=_now())

    async def add(self, draft: QuestionDraft, embedding: Sequence[float]) -> QuestionRecord:
        qid = new_id()
        record = self._record(draft, qid)
        self.rows[qid] = (record, list(embedding))
        return record

    async def get(self, question_id: UUID) -> QuestionRecord | None:
        hit = self.rows.get(question_id)
        return hit[0] if hit else None

    async def update(
        self, question_id: UUID, draft: QuestionDraft, embedding: Sequence[float] | None
    ) -> QuestionRecord | None:
        if question_id not in self.rows:
            return None
        _, old_vec = self.rows[question_id]
        freq = self.rows[question_id][0].frequency
        record = self._record(draft, question_id, freq)
        self.rows[question_id] = (record, list(embedding) if embedding is not None else old_vec)
        return record

    async def delete(self, question_id: UUID) -> bool:
        return self.rows.pop(question_id, None) is not None

    async def nearest(
        self, company_slug: str | None, round_type: str, embedding: Sequence[float]
    ) -> tuple[QuestionRecord, float] | None:
        best: tuple[QuestionRecord, float] | None = None
        for record, vec in self.rows.values():
            if record.company_slug != company_slug or record.round_type != round_type:
                continue
            sim = cosine(vec, embedding)
            if best is None or sim > best[1]:
                best = (record, sim)
        return best

    async def bump_frequency(self, question_id: UUID) -> None:
        record, vec = self.rows[question_id]
        self.rows[question_id] = (
            record.model_copy(update={"frequency": record.frequency + 1}),
            vec,
        )

    def _in_scope(self, record: QuestionRecord, scope: QuestionScope) -> bool:
        if record.company_slug is None:
            return scope.include_generic
        return record.company_slug in scope.company_slugs

    async def count_in_scope(self, scope: QuestionScope, round_type: str) -> int:
        return sum(
            1
            for r, _ in self.rows.values()
            if r.round_type == round_type and self._in_scope(r, scope)
        )

    async def search(self, criteria: RetrievalCriteria) -> list[QuestionRecord]:
        hits: list[tuple[QuestionRecord, list[float]]] = []
        for record, vec in self.rows.values():
            if record.round_type != criteria.round_type:
                continue
            if record.difficulty not in criteria.difficulties:
                continue
            if criteria.scope is not None and not self._in_scope(record, criteria.scope):
                continue
            if criteria.branch is not None and record.branch not in (None, criteria.branch):
                continue
            if record.id in criteria.exclude_ids:
                continue
            if criteria.not_asked_by is not None and criteria.asked_since is not None:
                key = (criteria.not_asked_by, record.id)
                if key in self.exposures and self.asked_at[key] >= criteria.asked_since:
                    continue
            hits.append((record, vec))
        hint = criteria.hint_vector
        if hint is not None:
            hits.sort(key=lambda h: 1 - cosine(h[1], hint))
        else:
            hits.sort(key=lambda h: (not h[0].verified, -h[0].frequency))
        return [r for r, _ in hits[: criteria.limit]]

    async def list_page(
        self,
        company_slug: str | None,
        round_type: str | None,
        cursor: tuple[datetime, UUID] | None,
        limit: int,
    ) -> list[QuestionRecord]:
        rows = [r for r, _ in self.rows.values()]
        if company_slug is not None:
            rows = [r for r in rows if r.company_slug == company_slug]
        if round_type is not None:
            rows = [r for r in rows if r.round_type == round_type]
        rows.sort(key=lambda r: (r.created_at, r.id), reverse=True)
        return rows[:limit]

    async def mark_asked(self, user_id: UUID, question_ids: Sequence[UUID]) -> None:
        for qid in question_ids:
            self.exposures.add((user_id, qid))
            self.asked_at[(user_id, qid)] = _now()


@dataclass
class MemContributions:
    rows: dict[UUID, ContributionRecord] = field(default_factory=dict)

    async def create(
        self,
        user_id: UserId | None,
        company_slug: str | None,
        round_type: str | None,
        raw_text: str,
    ) -> ContributionRecord:
        record = ContributionRecord(
            id=new_id(),
            user_id=user_id,
            company_slug=company_slug,
            round_type=round_type,
            raw_text=raw_text,
            assessment=None,
            status=ContributionStatus.PENDING,
            gift_code=None,
            reviewed_by=None,
            reviewed_at=None,
            created_at=_now(),
        )
        self.rows[record.id] = record
        return record

    async def get(self, contribution_id: UUID) -> ContributionRecord | None:
        return self.rows.get(contribution_id)

    async def save(self, record: ContributionRecord) -> ContributionRecord:
        self.rows[record.id] = record
        return record

    async def list_for_user(
        self, user_id: UserId, cursor: tuple[datetime, UUID] | None, limit: int
    ) -> list[ContributionRecord]:
        mine = [r for r in self.rows.values() if r.user_id == user_id]
        return sorted(mine, key=lambda r: r.created_at, reverse=True)[:limit]

    async def list_by_status(
        self, status: ContributionStatus, cursor: tuple[datetime, UUID] | None, limit: int
    ) -> list[ContributionRecord]:
        found = [r for r in self.rows.values() if r.status is status]
        return sorted(found, key=lambda r: r.created_at, reverse=True)[:limit]


@dataclass
class MemSessionDerived:
    drafts: list[SessionDerivedDraft] = field(default_factory=list)

    async def add(self, draft: SessionDerivedDraft) -> None:
        self.drafts.append(draft)
