"""Ingestion pipeline: PII scrub -> batched embeddings -> dedupe/merge -> insert (RAG.md §3)."""

from __future__ import annotations

from collections.abc import Sequence

from mockos.modules.corpus.application.ports import AgentsPort, Embedder, QuestionRepository
from mockos.modules.corpus.domain.batching import batched
from mockos.modules.corpus.domain.dedupe import is_duplicate
from mockos.modules.corpus.domain.models import IngestStats, QuestionDraft
from mockos.modules.corpus.domain.pii import regex_scrub
from mockos.modules.corpus.domain.policy import CorpusPolicy


class Ingestor:
    def __init__(
        self,
        *,
        questions: QuestionRepository,
        embedder: Embedder,
        agents: AgentsPort,
        policy: CorpusPolicy,
    ) -> None:
        self._questions = questions
        self._embedder = embedder
        self._agents = agents
        self._policy = policy

    async def scrub(self, text: str) -> str:
        """LLM scrubber first, then the regex floor. Any failure propagates: nothing is stored."""
        llm = await self._agents.scrub_pii(text)
        return regex_scrub(llm.text).text

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for chunk in batched(list(texts), self._policy.embedding_batch_size):
            vectors.extend(await self._embedder.embed(chunk))
        return vectors

    async def add_questions(self, drafts: Sequence[QuestionDraft]) -> IngestStats:
        """Insert new questions, or merge into a near-duplicate in the same company and round.

        Sequential on purpose: a later draft in the same batch can merge into an earlier insert.
        """
        if not drafts:
            return IngestStats()
        vectors = await self.embed([d.prompt for d in drafts])
        inserted = merged = 0
        threshold = self._policy.rag_dedupe_similarity
        for draft, vector in zip(drafts, vectors, strict=True):
            hit = await self._questions.nearest(draft.company_slug, draft.round_type, vector)
            if hit is not None and is_duplicate(hit[1], threshold):
                await self._questions.bump_frequency(hit[0].id)
                merged += 1
            else:
                await self._questions.add(draft, vector)
                inserted += 1
        return IngestStats(inserted=inserted, merged=merged)
