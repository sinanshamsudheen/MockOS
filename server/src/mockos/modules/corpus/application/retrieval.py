"""Question retrieval (RAG.md §4): structured filters, optional topic ordering by embedding,
exclusion of recently asked questions, and company -> track -> generic fallback widening."""

from __future__ import annotations

from datetime import datetime, timedelta

from mockos.modules.corpus.application.ports import CompanyRepository, Embedder, QuestionRepository
from mockos.modules.corpus.application.public import QuestionCandidate, RetrievalQuery
from mockos.modules.corpus.domain.lru import LruCache
from mockos.modules.corpus.domain.models import QuestionScope, RetrievalCriteria
from mockos.modules.corpus.domain.policy import CorpusPolicy
from mockos.modules.corpus.domain.retrieval import Scope, difficulty_range, widening_level
from mockos.shared.clock import utc_now


class Retriever:
    def __init__(
        self,
        *,
        companies: CompanyRepository,
        questions: QuestionRepository,
        embedder: Embedder,
        policy: CorpusPolicy,
    ) -> None:
        self._companies = companies
        self._questions = questions
        self._embedder = embedder
        self._policy = policy
        self._hints: LruCache[str, list[float]] = LruCache(policy.hint_cache_size)

    async def retrieve(self, query: RetrievalQuery) -> list[QuestionCandidate]:
        scope = None
        if query.company_slug is not None:
            scope = await self._company_scope(query.company_slug, query.round_type)
        hint = None
        if query.topic_hint:
            hint = await self._hint_vector(query.topic_hint)
        criteria = RetrievalCriteria(
            scope=scope,
            branch=query.branch,
            round_type=query.round_type,
            difficulties=difficulty_range(query.difficulty_min, query.difficulty_max),
            exclude_ids=tuple(query.exclude_ids),
            not_asked_by=query.user_id,
            asked_since=self._asked_since() if query.user_id is not None else None,
            hint_vector=tuple(hint) if hint is not None else None,
            limit=query.k,
        )
        rows = await self._questions.search(criteria)
        return [
            QuestionCandidate(
                id=r.id,
                prompt=r.prompt,
                topic=r.topic,
                round_type=r.round_type,
                difficulty=r.difficulty,
                reference_notes=r.reference_notes,
                verified=r.verified,
            )
            for r in rows
        ]

    async def _company_scope(self, company_slug: str, round_type: str) -> QuestionScope:
        """Company -> companies sharing a track -> generic (company_slug IS NULL).

        Counts are taken before user exclusions, so a user who has already seen many of a
        company's questions still stays on that company.
        """
        company = await self._companies.get(company_slug)
        tracks = company.tracks if company is not None else []
        siblings = await self._companies.slugs_sharing_tracks(tracks)
        own = QuestionScope(company_slugs=(company_slug,))
        track = QuestionScope(company_slugs=tuple(sorted({company_slug, *siblings})))
        level = widening_level(
            await self._questions.count_in_scope(own, round_type),
            await self._questions.count_in_scope(track, round_type),
            self._policy.rag_min_company_questions,
        )
        if level is Scope.COMPANY:
            return own
        if level is Scope.TRACK:
            return track
        # Widening is a superset: the company's own and track questions stay in scope.
        return QuestionScope(company_slugs=track.company_slugs, include_generic=True)

    async def _hint_vector(self, hint: str) -> list[float]:
        key = " ".join(hint.lower().split())
        cached = self._hints.get(key)
        if cached is not None:
            return cached
        vector = (await self._embedder.embed([key]))[0]
        self._hints.put(key, vector)
        return vector

    def _asked_since(self) -> datetime | None:
        days = self._policy.rag_exclude_asked_days
        return None if days == 0 else utc_now() - timedelta(days=days)
