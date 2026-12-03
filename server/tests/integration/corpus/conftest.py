"""Shared wiring for corpus integration tests: real SQL repositories on Postgres+pgvector with
fake embedder, agents, gift issuer and admin checker."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from tests.unit.corpus.fakes import FakeAgents, FakeEmbedder, FakeGifts

from mockos.modules.agents.application.public import ContributionAssessmentResult
from mockos.modules.corpus.application.services import CorpusService
from mockos.modules.corpus.domain.curated import CompanyData, CompanyProfileData
from mockos.modules.corpus.domain.gate import GateThresholds
from mockos.modules.corpus.domain.policy import CorpusPolicy
from mockos.modules.corpus.persistence.companies import SqlCompanyRepository
from mockos.modules.corpus.persistence.contributions import (
    SqlContributionRepository,
    SqlSessionDerivedRepository,
)
from mockos.modules.corpus.persistence.questions import SqlQuestionRepository
from mockos.shared.auth import AdminChecker
from mockos.shared.db import SessionFactory
from mockos.shared.di import ServiceRegistry
from mockos.shared.types import UserId

POLICY = CorpusPolicy(
    rag_min_company_questions=2,
    rag_dedupe_similarity=0.92,
    rag_exclude_asked_days=30,
    embedding_batch_size=100,
    hint_cache_size=8,
    contribution_gate=GateThresholds(accept_min=0.6, reject_below=0.4),
)


def _seed(slug: str, name: str, tracks: list[str]) -> CompanyData:
    return CompanyData(slug=slug, name=name, tracks=tracks, profile=CompanyProfileData())


SEED_COMPANIES = [
    _seed("tcs-nqt", "TCS NQT", ["mass_recruiter"]),
    _seed("infosys-infytq", "Infosys InfyTQ", ["mass_recruiter"]),
    _seed("amazon-india", "Amazon India", ["faang"]),
]


@dataclass
class FakeAdmins:
    admins: set[UUID] = field(default_factory=set)

    async def is_admin(self, user_id: UserId) -> bool:
        return UUID(str(user_id)) in self.admins


@dataclass
class CorpusWiring:
    service: CorpusService
    admins: FakeAdmins
    agents: FakeAgents
    gifts: FakeGifts
    embedder: FakeEmbedder


def build_wiring(
    sessions: SessionFactory,
    *,
    agents: FakeAgents | None = None,
    gifts: FakeGifts | None = None,
) -> CorpusWiring:
    agents = agents or FakeAgents()
    gifts = gifts or FakeGifts()
    embedder = FakeEmbedder()
    service = CorpusService(
        companies=SqlCompanyRepository(sessions),
        questions=SqlQuestionRepository(sessions),
        contributions=SqlContributionRepository(sessions),
        session_derived=SqlSessionDerivedRepository(sessions),
        embedder=embedder,
        agents=agents,
        gifts=gifts,
        policy=POLICY,
    )
    return CorpusWiring(service, FakeAdmins(), agents, gifts, embedder)


def register_corpus(wiring: CorpusWiring, registry: ServiceRegistry) -> None:
    registry.register(CorpusService, wiring.service)
    registry.register(AdminChecker, wiring.admins)  # type: ignore[type-abstract]


def assessment(
    completeness: float, specificity: float, questions: list[str] | None = None
) -> ContributionAssessmentResult:
    return ContributionAssessmentResult(
        completeness=completeness,
        specificity=specificity,
        questions=questions or [],
        feedback=None if completeness >= 0.6 else "add more detail",
    )  # fmt: skip
