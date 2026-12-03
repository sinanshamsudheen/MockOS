"""Application-test harness: in-memory repositories and fake facades for every port."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID, uuid4

import pytest

from mockos.modules.agents.application.public import (
    AgentsFacade,
    ChatMessage,
    PersonaInfo,
    PromptContext,
    Turn,
)
from mockos.modules.code_exec.application.public import (
    AssignedProblem,
    CodeExecFacade,
    ProblemCriteria,
    SubmissionSummary,
)
from mockos.modules.corpus.application.public import (
    Company,
    CorpusFacade,
    QuestionCandidate,
    RetrievalQuery,
    SessionIngestRequest,
)
from mockos.modules.evaluation.application.public import (
    EvaluationFacade,
    ExplainTurnRequest,
    ReportRequest,
    ScoreTurnRequest,
    ThoughtRecord,
    TurnEvaluation,
    Word,
)
from mockos.modules.identity.application.public import CandidateContext, IdentityFacade
from mockos.modules.interview.application.config import InterviewConfig
from mockos.modules.interview.application.ports import (
    CheckpointRecord,
    IceServerConfig,
    IceServerProvider,
    SessionRecord,
    TranscriptRow,
)
from mockos.modules.interview.application.registry import SessionRegistry
from mockos.modules.interview.application.services import InterviewService
from mockos.modules.interview.domain.rules import RulesConfig
from mockos.shared.events import (
    Event,
    EventBus,
    NoticeRaised,
    PhaseChanged,
    ReportReady,
    SessionEnded,
    SessionEnding,
    SessionInterrupted,
    SessionStarted,
)
from mockos.shared.types import (
    AgentId,
    AnswerColor,
    Branch,
    InterviewMode,
    Pose,
    SessionId,
    SessionStatus,
    UserId,
)

T0 = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)


def uid() -> UserId:
    return UserId(uuid4())


def sid() -> SessionId:
    return SessionId(uuid4())


class FakeClock:
    """Session clock whose ``now_ms`` the test controls."""

    def __init__(self, offset_ms: int = 0) -> None:
        self.ms = offset_ms

    def now_ms(self) -> int:
        return self.ms


class FakeWall:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


class InMemorySessions:
    def __init__(self) -> None:
        self.rows: dict[SessionId, SessionRecord] = {}
        self.fail = False

    async def insert(self, record: SessionRecord) -> None:
        self.rows[record.id] = record

    async def get(self, session_id: SessionId) -> SessionRecord | None:
        return self.rows.get(session_id)

    async def list_page(
        self, user_id: UserId, limit: int, after: tuple[datetime, UUID] | None
    ) -> list[SessionRecord]:
        items = sorted(
            (r for r in self.rows.values() if r.user_id == user_id),
            key=lambda r: (r.created_at, r.id),
            reverse=True,
        )
        if after is not None:
            items = [r for r in items if (r.created_at, r.id) < after]
        return items[:limit]

    async def count_created_since(self, user_id: UserId, since: datetime) -> int:
        return sum(1 for r in self.rows.values() if r.user_id == user_id and r.created_at >= since)

    async def update_lifecycle(self, record: SessionRecord) -> None:
        if self.fail:
            raise ConnectionError("db down")
        self.rows[record.id] = record

    async def delete(self, session_id: SessionId) -> None:
        self.rows.pop(session_id, None)

    async def mark_stale_active_interrupted(self) -> int:
        count = 0
        for key, row in list(self.rows.items()):
            if row.status == SessionStatus.ACTIVE:
                self.rows[key] = row.model_copy(update={"status": SessionStatus.INTERRUPTED})
                count += 1
        return count

    async def list_recent(self, limit: int) -> list[SessionRecord]:
        items = [r for r in self.rows.values() if r.latency_stats is not None]
        return sorted(items, key=lambda r: r.created_at, reverse=True)[:limit]


class InMemoryCheckpoints:
    def __init__(self) -> None:
        self.rows: dict[SessionId, CheckpointRecord] = {}

    async def upsert_if_newer(self, record: CheckpointRecord) -> None:
        current = self.rows.get(record.session_id)
        if current is None or record.version >= current.version:
            self.rows[record.session_id] = record

    async def get(self, session_id: SessionId) -> CheckpointRecord | None:
        return self.rows.get(session_id)

    async def delete_for_sessions_ended_before(self, cutoff: datetime) -> int:
        return 0


class InMemoryTranscripts:
    def __init__(self) -> None:
        self.rows: dict[SessionId, dict[int, TranscriptRow]] = {}

    async def insert_many(self, session_id: SessionId, rows: list[TranscriptRow]) -> None:
        bucket = self.rows.setdefault(session_id, {})
        for row in rows:
            bucket.setdefault(row.seq, row)

    async def list_for_session(self, session_id: SessionId) -> list[TranscriptRow]:
        return [self.rows.get(session_id, {})[k] for k in sorted(self.rows.get(session_id, {}))]


class FakeAgents:
    def __init__(self) -> None:
        self.voice = {
            AgentId.TECHNICAL: "voice-tech",
            AgentId.HR: "voice-hr",
            AgentId.STRESS: "voice-stress",
        }
        self.prompts: list[PromptContext] = []

    def get_persona(self, agent: AgentId) -> PersonaInfo:
        return PersonaInfo(
            id=agent,
            display_name=agent.value,
            role_title=agent.value,
            allowed_poses=[],
            default_pose=Pose.SKEPTICAL if agent == AgentId.STRESS else Pose.IDLE,
            can_interrupt=agent == AgentId.STRESS,
            voice_id=self.voice[agent],
        )

    def build_system_prompt(self, ctx: PromptContext) -> str:
        self.prompts.append(ctx)
        return f"prompt:{ctx.agent.value}:{ctx.phase.value}"

    def build_history(self, turns: list[Turn]) -> list[ChatMessage]:
        return [ChatMessage(role="user", content=f"[{t.speaker}] {t.text}") for t in turns]


class FakeCodeExec:
    def __init__(self) -> None:
        self.assigned: list[tuple[SessionId, ProblemCriteria]] = []
        self.submissions: list[SubmissionSummary] = []

    async def assign_problem(
        self, session_id: SessionId, criteria: ProblemCriteria, now_ms: int
    ) -> AssignedProblem | None:
        self.assigned.append((session_id, criteria))
        return None

    async def list_submissions(self, session_id: SessionId) -> list[SubmissionSummary]:
        return list(self.submissions)


class FakeCorpus:
    def __init__(self) -> None:
        self.companies: dict[str, Company] = {}
        self.questions: list[QuestionCandidate] = []
        self.asked: list[list[UUID]] = []
        self.ingested: list[SessionIngestRequest] = []
        self.queries: list[RetrievalQuery] = []

    async def list_companies(self) -> list[Company]:
        return list(self.companies.values())

    async def get_company(self, slug: str) -> Company | None:
        return self.companies.get(slug)

    async def retrieve_questions(self, query: RetrievalQuery) -> list[QuestionCandidate]:
        self.queries.append(query)
        return list(self.questions)

    async def mark_questions_asked(self, user_id: UserId, question_ids: list[UUID]) -> None:
        self.asked.append(list(question_ids))

    async def ingest_session(self, request: SessionIngestRequest) -> None:
        self.ingested.append(request)


class FakeEvaluation:
    def __init__(self) -> None:
        self.thoughts: list[ThoughtRecord] = []
        self.next_claimed_complexity: str | None = None
        self.explained: list[ExplainTurnRequest] = []
        self.reports: list[ReportRequest] = []
        self.scores: list[ScoreTurnRequest] = []
        self.next_quality = 0.8
        self.next_comfort = 0.5

    async def score_turn(self, request: ScoreTurnRequest) -> TurnEvaluation:
        self.scores.append(request)
        return TurnEvaluation(
            seq=request.seq,
            quality=self.next_quality,
            comfort=self.next_comfort,
            technical_accuracy=0.5,
            clarity=0.5,
            completeness=0.5,
            acoustic_confidence=0.5,
            confidence=0.5,
            color=AnswerColor.GREEN,
            claimed_complexity=self.next_claimed_complexity,
        )

    async def record_thought(self, record: ThoughtRecord) -> None:
        self.thoughts.append(record)

    async def explain_turn(self, request: ExplainTurnRequest) -> None:
        self.explained.append(request)

    async def start_report(self, request: ReportRequest) -> None:
        self.reports.append(request)

    def encode_words(self, words: list[Word], base_ms: int) -> bytes:
        return json.dumps([w.model_dump() for w in words]).encode()

    def decode_words(self, blob: bytes, text: str, base_ms: int) -> list[Word]:
        return [Word(**w) for w in json.loads(blob)]


class FakeIdentity:
    def __init__(self) -> None:
        self.ctx: CandidateContext | None = make_ctx()
        self.admin = False

    async def get_candidate_context(self, user_id: UserId) -> CandidateContext | None:
        if self.ctx is None:
            return None
        return self.ctx.model_copy(update={"user_id": user_id})

    async def is_admin(self, user_id: UserId) -> bool:
        return self.admin

    async def first_name(self, user_id: UserId) -> str | None:
        return "Asha"

    async def issue_gift_code(self, issuer_id: UserId, contribution_id: UUID) -> str:
        return "GIFT"

    async def delete_account(self, user_id: UserId) -> None:
        return None


def make_ctx(**overrides: object) -> CandidateContext:
    base: dict[str, object] = {
        "user_id": uid(),
        "first_name": "Asha",
        "branch": Branch.CS,
        "target_companies": [],
        "corpus_consent": False,
        "placed_company": None,
        "has_access": True,
        "access_until": None,
        "is_admin": False,
        "resume_summary": "Built a trie service.",
    }
    base.update(overrides)
    return CandidateContext(**base)  # type: ignore[arg-type]


class FakeIce:
    def ice_servers_for(self, session_id: SessionId) -> list[IceServerConfig]:
        return [IceServerConfig(urls=["stun:turn.test:3478"])]


RULES = RulesConfig(
    stress_comfort_threshold=0.85,
    stress_consecutive_turns=2,
    stress_long_answer_ms=75_000,
    silence_nudge_ms=8_000,
    silence_skip_ms=30_000,
)


def make_config(**overrides: object) -> InterviewConfig:
    base: dict[str, object] = {
        "rules": RULES,
        "max_concurrent_sessions": 2,
        "capacity_retry_after_s": 60,
        "sessions_per_user_per_day": 3,
        "maintenance_mode": False,
        "session_grace_ms": 300_000,
        "reconnect_grace_s": 30.0,
        "resume_max_checkpoint_age_s": 30,
        "checkpoint_retention_days": 7,
        "write_behind_buffer_max": 2000,
        "write_behind_retry_s": 0.0,
        "llm_token_budget": 200_000,
        "tts_char_budget": 60_000,
        "turn_ttl_s": 7200,
        "rag_top_k": 5,
        "rag_max_snippets": 3,
        "models": {"spoken": "m-spoken", "fast": "m-fast", "report": "m-report"},
    }
    base.update(overrides)
    return InterviewConfig.model_validate(base)


async def _immediate(_: float) -> None:
    await asyncio.sleep(0)


@dataclass
class Harness:
    service: InterviewService
    bus: EventBus
    sessions: InMemorySessions
    checkpoints: InMemoryCheckpoints
    transcripts: InMemoryTranscripts
    agents: FakeAgents
    code_exec: FakeCodeExec
    corpus: FakeCorpus
    evaluation: FakeEvaluation
    identity: FakeIdentity
    wall: FakeWall
    clocks: list[FakeClock] = field(default_factory=list)
    events: list[object] = field(default_factory=list)

    @property
    def registry(self) -> SessionRegistry:
        return self.service._registry

    async def settle(self, rounds: int = 25) -> None:
        for _ in range(rounds):
            await asyncio.sleep(0)

    def live_clock(self) -> FakeClock:
        return self.clocks[-1]

    async def new_candidate_session(
        self,
        user: UserId | None = None,
        *,
        mode: InterviewMode = InterviewMode.FULL_PANEL,
        branch: Branch = Branch.CS,
        company_slug: str | None = None,
        focus_topic: object = None,
    ) -> tuple[UserId, SessionId]:
        from mockos.shared.types import FocusTopic

        owner = user or uid()
        dto = await self.service.create_session(
            owner,
            mode=mode,
            branch=branch,
            company_slug=company_slug,
            focus_topic=cast(FocusTopic | None, focus_topic),
        )
        return owner, SessionId(dto.session_id)


@pytest.fixture
def make_harness() -> Callable[..., Harness]:
    def _make(
        *,
        config: InterviewConfig | None = None,
        grace_sleep: Callable[[float], Awaitable[None]] = _immediate,
        limit_sleep: Callable[[float], Awaitable[None]] | None = None,
        identity: FakeIdentity | None = None,
        registry: SessionRegistry | None = None,
    ) -> Harness:
        bus = EventBus()
        sessions = InMemorySessions()
        checkpoints = InMemoryCheckpoints()
        transcripts = InMemoryTranscripts()
        agents = FakeAgents()
        code_exec = FakeCodeExec()
        corpus = FakeCorpus()
        evaluation = FakeEvaluation()
        ident = identity or FakeIdentity()
        wall = FakeWall()
        harness_clocks: list[FakeClock] = []

        def clock_factory(offset: int) -> FakeClock:
            clock = FakeClock(offset)
            harness_clocks.append(clock)
            return clock

        async def never_sleep(_: float) -> None:
            await asyncio.Event().wait()

        service = InterviewService(
            config=config or make_config(),
            sessions=sessions,
            checkpoints=checkpoints,
            transcripts=transcripts,
            agents=cast(AgentsFacade, agents),
            code_exec=cast(CodeExecFacade, code_exec),
            corpus=cast(CorpusFacade, corpus),
            evaluation=cast(EvaluationFacade, evaluation),
            identity=cast(IdentityFacade, ident),
            ice=cast(IceServerProvider, FakeIce()),
            bus=bus,
            wall_clock=wall,
            clock_factory=clock_factory,
            registry=registry,
            grace_sleep=grace_sleep,
            limit_sleep=limit_sleep or never_sleep,
        )
        harness = Harness(
            service=service,
            bus=bus,
            sessions=sessions,
            checkpoints=checkpoints,
            transcripts=transcripts,
            agents=agents,
            code_exec=code_exec,
            corpus=corpus,
            evaluation=evaluation,
            identity=ident,
            wall=wall,
            clocks=harness_clocks,
        )
        recorder = _recorder(harness)
        bus.subscribe(PhaseChanged, recorder)
        bus.subscribe(SessionStarted, recorder)
        bus.subscribe(SessionEnded, recorder)
        bus.subscribe(SessionEnding, recorder)
        bus.subscribe(SessionInterrupted, recorder)
        bus.subscribe(NoticeRaised, recorder)
        bus.subscribe(ReportReady, recorder)
        return harness

    return _make


def _recorder(harness: Harness) -> Callable[[Event], Coroutine[Any, Any, None]]:
    async def _record(event: Event) -> None:
        harness.events.append(event)

    return _record


@pytest.fixture
def harness(make_harness: Callable[..., Harness]) -> Harness:
    return make_harness()
