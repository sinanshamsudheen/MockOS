"""Fakes for code_exec application tests (in-memory; no DB, no network)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import UUID

import pytest

from mockos.modules.code_exec.application.ports import SessionGateInfo
from mockos.modules.code_exec.application.services import CodeExecService, ExecutionPolicy
from mockos.modules.code_exec.domain.errors import SandboxUnavailableError
from mockos.modules.code_exec.domain.models import (
    Checker,
    CodeCase,
    ExecutionResult,
    ProblemMeta,
    StageOutput,
    SubmissionRecord,
)
from mockos.shared.events import CodeEvaluated, CodeProblemOpened, Event, EventBus, NoticeRaised
from mockos.shared.types import (
    Difficulty,
    Language,
    Phase,
    SessionId,
    SessionStatus,
    UserId,
)

OWNER = UserId(UUID(int=0xA))
OTHER = UserId(UUID(int=0xB))
SESSION = SessionId(UUID(int=0x100))
PROBLEM_ID = UUID(int=0x200)

Runner = Callable[[Language, str, str], ExecutionResult]


def ok_execution(stdout: str) -> ExecutionResult:
    return ExecutionResult(run=StageOutput(stdout=stdout, exit_code=0))


@dataclass
class FakeGate:
    sessions: dict[SessionId, SessionGateInfo] = field(default_factory=dict)

    async def get(self, session_id: SessionId) -> SessionGateInfo | None:
        return self.sessions.get(session_id)


@dataclass
class FakeRunner:
    behaviour: Runner = lambda _lang, _src, stdin: ok_execution(stdin)
    delay_s: float = 0.0
    fail: bool = False
    calls: list[str] = field(default_factory=list)
    versions: dict[Language, str] | None = None
    versions_fail: bool = False

    async def execute(self, language: Language, source: str, stdin: str) -> ExecutionResult:
        self.calls.append(stdin)
        if self.fail:
            raise SandboxUnavailableError("piston down")
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        return self.behaviour(language, source, stdin)

    async def language_versions(self) -> dict[Language, str]:
        if self.versions_fail:
            raise SandboxUnavailableError("piston down")
        return self.versions or {lang: "1.0" for lang in Language}


@dataclass
class FakeProblems:
    problems: dict[UUID, ProblemMeta] = field(default_factory=dict)
    cases: dict[UUID, list[CodeCase]] = field(default_factory=dict)
    assignments: dict[SessionId, UUID] = field(default_factory=dict)

    async def list_catalog(self) -> list[ProblemMeta]:
        return list(self.problems.values())

    async def get_problem(self, problem_id: UUID) -> ProblemMeta | None:
        return self.problems.get(problem_id)

    async def list_cases(self, problem_id: UUID) -> list[CodeCase]:
        return list(self.cases.get(problem_id, []))

    async def get_assigned(self, session_id: SessionId) -> UUID | None:
        return self.assignments.get(session_id)

    async def assign_if_absent(self, session_id: SessionId, problem_id: UUID) -> bool:
        if session_id in self.assignments:
            return False
        self.assignments[session_id] = problem_id
        return True

    async def upsert_problem(self, seed: object) -> UUID:  # pragma: no cover - unused here
        raise NotImplementedError


@dataclass
class FakeSubmissions:
    records: dict[UUID, SubmissionRecord] = field(default_factory=dict)

    async def insert(self, record: SubmissionRecord) -> None:
        self.records[record.submission_id] = record

    async def save_result(self, record: SubmissionRecord) -> None:
        self.records[record.submission_id] = record

    async def get(self, submission_id: UUID) -> SubmissionRecord | None:
        return self.records.get(submission_id)

    async def list_for_session(self, session_id: SessionId) -> list[SubmissionRecord]:
        return [r for r in self.records.values() if r.session_id == session_id]


@dataclass
class Harness:
    service: CodeExecService
    gate: FakeGate
    problems: FakeProblems
    submissions: FakeSubmissions
    runner: FakeRunner
    bus: EventBus
    events: list[object]
    clock: list[int]

    def set_phase(self, phase: Phase | None, status: SessionStatus = SessionStatus.ACTIVE) -> None:
        self.gate.sessions[SESSION] = SessionGateInfo(
            session_id=SESSION,
            user_id=OWNER,
            status=status,
            phase=phase,
            session_ms=12_000,
            claimed_complexity="O(n)",
        )


def sample_meta(problem_id: UUID = PROBLEM_ID) -> ProblemMeta:
    return ProblemMeta(
        problem_id=problem_id,
        slug="two-sum-count",
        title="Two Sum Count",
        statement_md="# Two Sum Count",
        difficulty=Difficulty.EASY,
        tags=("arrays",),
        company_slugs=(),
        starter_code={lang.value: "// starter" for lang in Language},
        time_limit_ms=2000,
        memory_limit_mb=256,
        expected_complexity="O(n)",
        checker=Checker.EXACT,
    )


def sample_cases() -> list[CodeCase]:
    return [
        CodeCase(name="sample_one", stdin="1", expected="1", hidden=False),
        CodeCase(name="sample_two", stdin="2", expected="2", hidden=False),
        CodeCase(name="secret_empty", stdin="SECRET_IN_1", expected="SECRET_OUT_1", hidden=True),
        CodeCase(name="secret_big", stdin="SECRET_IN_2", expected="SECRET_OUT_2", hidden=True),
    ]


def make_harness(
    *,
    sync_wait_s: float = 1.0,
    behaviour: Runner | None = None,
    delay_s: float = 0.0,
    fail: bool = False,
    min_interval_ms: int = 2000,
) -> Harness:
    problems = FakeProblems(
        problems={PROBLEM_ID: sample_meta()},
        cases={PROBLEM_ID: sample_cases()},
        assignments={SESSION: PROBLEM_ID},
    )
    gate = FakeGate()
    submissions = FakeSubmissions()
    runner = FakeRunner(
        behaviour=behaviour or (lambda _l, _s, stdin: ok_execution(stdin)),
        delay_s=delay_s,
        fail=fail,
    )
    bus = EventBus()
    events: list[object] = []

    async def record(event: Event) -> None:
        events.append(event)

    bus.subscribe(CodeEvaluated, record)
    bus.subscribe(CodeProblemOpened, record)
    bus.subscribe(NoticeRaised, record)

    clock: list[int] = [0]
    service = CodeExecService(
        gate=gate,
        problems=problems,
        submissions=submissions,
        runner=runner,
        bus=bus,
        policy=ExecutionPolicy(sync_wait_s=sync_wait_s, min_interval_ms=min_interval_ms),
        clock=lambda: clock[0],
    )
    harness = Harness(service, gate, problems, submissions, runner, bus, events, clock)
    harness.set_phase(Phase.CODING)
    return harness


@pytest.fixture
def harness() -> Harness:
    return make_harness()
