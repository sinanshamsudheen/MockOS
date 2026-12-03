"""Integration fixtures: real Postgres repositories with fake cross-module facades."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

import pytest

from mockos.modules.agents.application.public import AgentsFacade, ChatMessage, PersonaInfo, Turn
from mockos.modules.code_exec.application.public import CodeExecFacade, SubmissionSummary
from mockos.modules.corpus.application.public import Company, CompanyProfile, CorpusFacade
from mockos.modules.evaluation.application.public import EvaluationFacade, Word
from mockos.modules.identity.application.public import CandidateContext, IdentityFacade
from mockos.modules.interview.application.config import InterviewConfig
from mockos.modules.interview.application.ports import IceServerConfig, IceServerProvider
from mockos.modules.interview.application.services import InterviewService
from mockos.modules.interview.domain.rules import RulesConfig
from mockos.modules.interview.persistence.repositories import (
    SqlCheckpointRepository,
    SqlSessionRepository,
    SqlTranscriptRepository,
)
from mockos.shared.auth import AdminChecker
from mockos.shared.db import SessionFactory
from mockos.shared.di import ServiceRegistry
from mockos.shared.events import EventBus
from mockos.shared.types import AgentId, Branch, Pose, SessionId, UserId


class FakeAgents:
    def get_persona(self, agent: AgentId) -> PersonaInfo:
        return PersonaInfo(
            id=agent,
            display_name=agent.value,
            role_title=agent.value,
            allowed_poses=[Pose.IDLE],
            default_pose=Pose.IDLE,
            can_interrupt=False,
            voice_id=f"voice-{agent.value}",
        )

    def build_system_prompt(self, ctx: Any) -> str:
        return f"prompt:{ctx.agent.value}"

    def build_history(self, turns: list[Turn]) -> list[ChatMessage]:
        return [ChatMessage(role="user", content=t.text) for t in turns]


class FakeEvaluation:
    async def score_turn(self, request: Any) -> Any:
        raise RuntimeError("scoring is not exercised in route tests")

    async def record_thought(self, record: Any) -> None:
        return None

    async def explain_turn(self, request: Any) -> None:
        return None

    async def start_report(self, request: Any) -> None:
        return None

    def encode_words(self, words: list[Word], base_ms: int) -> bytes:
        return json.dumps([w.model_dump() for w in words]).encode()

    def decode_words(self, blob: bytes, text: str, base_ms: int) -> list[Word]:
        return [Word(**w) for w in json.loads(blob)]


class FakeCodeExec:
    async def assign_problem(self, session_id: Any, criteria: Any, now_ms: int) -> None:
        return None

    async def list_submissions(self, session_id: SessionId) -> list[SubmissionSummary]:
        return []


class FakeCorpus:
    def __init__(self) -> None:
        self.companies = {
            "acme": Company(
                slug="acme",
                name="Acme Corp",
                tracks=["mass_recruiter"],
                profile=CompanyProfile(branches=[Branch.CS, Branch.ECE]),
            )
        }

    async def list_companies(self) -> list[Company]:
        return list(self.companies.values())

    async def get_company(self, slug: str) -> Company | None:
        return self.companies.get(slug)

    async def retrieve_questions(self, query: Any) -> list[Any]:
        return []

    async def mark_questions_asked(self, user_id: UserId, question_ids: list[UUID]) -> None:
        return None

    async def ingest_session(self, request: Any) -> None:
        return None


class FakeIdentity:
    def __init__(self) -> None:
        self.has_profile = True
        self.has_access = True

    async def get_candidate_context(self, user_id: UserId) -> CandidateContext | None:
        if not self.has_profile:
            return None
        return CandidateContext(
            user_id=user_id,
            first_name="Asha",
            branch=Branch.CS,
            target_companies=[],
            corpus_consent=False,
            placed_company=None,
            has_access=self.has_access,
            access_until=None,
            is_admin=False,
            resume_summary=None,
        )

    async def is_admin(self, user_id: UserId) -> bool:
        return False


class FakeIce:
    def ice_servers_for(self, session_id: SessionId) -> list[IceServerConfig]:
        return [IceServerConfig(urls=["stun:turn.test:3478"])]


class FakeAdminChecker:
    def __init__(self, admins: set[UserId]) -> None:
        self._admins = admins

    async def is_admin(self, user_id: UserId) -> bool:
        return user_id in self._admins


RULES = RulesConfig(
    stress_comfort_threshold=0.85,
    stress_consecutive_turns=2,
    stress_long_answer_ms=75_000,
    silence_nudge_ms=8_000,
    silence_skip_ms=30_000,
)


def integration_config(**overrides: object) -> InterviewConfig:
    base: dict[str, object] = {
        "rules": RULES,
        "max_concurrent_sessions": 2,
        "capacity_retry_after_s": 60,
        "sessions_per_user_per_day": 3,
        "maintenance_mode": False,
        "session_grace_ms": 300_000,
        "reconnect_grace_s": 0.0,
        "resume_max_checkpoint_age_s": 30,
        "checkpoint_retention_days": 7,
        "write_behind_buffer_max": 2000,
        "write_behind_retry_s": 0.0,
        "llm_token_budget": 200_000,
        "tts_char_budget": 60_000,
        "turn_ttl_s": 7200,
        "rag_top_k": 5,
        "rag_max_snippets": 3,
        "models": {"spoken": "m", "fast": "m", "report": "m"},
    }
    base.update(overrides)
    return InterviewConfig.model_validate(base)


@dataclass
class InterviewEnv:
    session_factory: SessionFactory
    sessions: SqlSessionRepository
    checkpoints: SqlCheckpointRepository
    transcripts: SqlTranscriptRepository
    identity: FakeIdentity
    admins: set[UserId]
    config: InterviewConfig
    services: list[InterviewService] = field(default_factory=list)

    def build_service(self) -> InterviewService:
        service = InterviewService(
            config=self.config,
            sessions=self.sessions,
            checkpoints=self.checkpoints,
            transcripts=self.transcripts,
            agents=cast(AgentsFacade, FakeAgents()),
            code_exec=cast(CodeExecFacade, FakeCodeExec()),
            corpus=cast(CorpusFacade, FakeCorpus()),
            evaluation=cast(EvaluationFacade, FakeEvaluation()),
            identity=cast(IdentityFacade, self.identity),
            ice=cast(IceServerProvider, FakeIce()),
            bus=EventBus(),
            wall_clock=lambda: datetime.now(UTC),
        )
        self.services.append(service)
        return service

    def register(self, service: InterviewService) -> Callable[[ServiceRegistry, EventBus], None]:
        def _register(registry: ServiceRegistry, bus: EventBus) -> None:
            registry.register(InterviewService, service)
            registry.register(AdminChecker, FakeAdminChecker(self.admins))  # type: ignore[type-abstract]

        return _register


@pytest.fixture
def interview_env(clean_db: SessionFactory) -> InterviewEnv:
    return InterviewEnv(
        session_factory=clean_db,
        sessions=SqlSessionRepository(clean_db),
        checkpoints=SqlCheckpointRepository(clean_db),
        transcripts=SqlTranscriptRepository(clean_db),
        identity=FakeIdentity(),
        admins=set(),
        config=integration_config(),
    )


__all__ = ["AgentId", "Branch", "IceServerConfig", "InterviewEnv", "SessionId", "UserId", "Word"]
