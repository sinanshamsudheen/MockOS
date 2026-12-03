"""Corpus tuning values (all sourced from Settings in bootstrap) and the verified rule."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.corpus.domain.gate import GateThresholds


class CorpusPolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    rag_min_company_questions: int = Field(ge=1)
    rag_dedupe_similarity: float = Field(ge=0, le=1)
    rag_exclude_asked_days: int = Field(ge=0)
    embedding_batch_size: int = Field(ge=1)
    hint_cache_size: int = Field(ge=1)
    contribution_gate: GateThresholds


def verified_flag(reported_verified: bool, company_slug: str | None) -> bool:
    """FR-CORP-3: a session row is verified only when the caller reported a placement at the
    session's company (the caller compares at ingestion time) and a company is known."""
    return reported_verified and company_slug is not None
