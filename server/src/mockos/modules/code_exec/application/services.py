"""CodeExecService: implements ``CodeExecFacade`` (public.py) and the API use cases.

Execution flow (CODE_EXECUTION.md §3): validate, rate-limit, insert a queued row, run the
sandbox with bounded concurrency, persist, publish ``CodeEvaluated``. Work that outlives
``sync_wait_s`` continues in the background and the caller gets ``queued``/``running``.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.modules.code_exec.application.errors import (
    NoProblemAssignedError,
    SessionNotActiveError,
    WrongPhaseError,
)
from mockos.modules.code_exec.application.ports import (
    CodeRunner,
    ProblemRepository,
    SessionGate,
    SessionGateInfo,
    SubmissionRepository,
)
from mockos.modules.code_exec.application.public import (
    AssignedProblem,
    ProblemCriteria,
    SubmissionSummary,
)
from mockos.modules.code_exec.application.views import (
    LanguagesView,
    LanguageView,
    ProblemView,
    SampleView,
    StarterView,
    SubmissionView,
    TestOutcomeView,
)
from mockos.modules.code_exec.domain.errors import SandboxUnavailableError
from mockos.modules.code_exec.domain.feedback import render_code_result
from mockos.modules.code_exec.domain.models import (
    CaseResult,
    CaseVerdict,
    CodeCase,
    EvaluationReport,
    ExecutionResult,
    ProblemMeta,
    ScalingFit,
    SubmissionRecord,
)
from mockos.modules.code_exec.domain.output import exception_name, sanitize, truncate_bytes
from mockos.modules.code_exec.domain.ratelimit import SessionRunLimiter
from mockos.modules.code_exec.domain.scaling import fit_scaling
from mockos.modules.code_exec.domain.selection import select_problem
from mockos.modules.code_exec.domain.verdicts import (
    build_report,
    execution_failed_report,
    judge,
)
from mockos.shared.clock import monotonic_ms
from mockos.shared.errors import InvalidRequestError, NotFoundError, RateLimitedError
from mockos.shared.events import CodeEvaluated, CodeProblemOpened, EventBus, NoticeRaised
from mockos.shared.tasks import fire_and_forget
from mockos.shared.types import (
    Language,
    Phase,
    SessionId,
    SessionStatus,
    SubmissionKind,
    SubmissionStatus,
    UserId,
    new_id,
)

logger = logging.getLogger(__name__)

_DISPLAY_NAMES: dict[Language, str] = {
    Language.PYTHON: "Python 3",
    Language.JAVA: "Java",
    Language.CPP: "C++",
    Language.C: "C",
    Language.JAVASCRIPT: "JavaScript (Node.js)",
    Language.GO: "Go",
}
_UNKNOWN_VERSION = "unknown"


class ExecutionPolicy(BaseModel):
    """Tunables passed in from Settings by bootstrap (CODE_* settings, CODE_EXECUTION.md)."""

    model_config = ConfigDict(frozen=True)

    max_source_bytes: int = 65_536
    output_truncate_bytes: int = 4096
    min_interval_ms: int = 2000
    sync_wait_s: float = 1.5
    concurrency: int = 4
    scale_repeats: int = 3
    run_timeout_ms: int = 3000
    # Observed-scaling bucket boundaries; bootstrap passes CODE_SCALING_* from Settings.
    linear_max_slope: float = 1.3
    nlogn_max_slope: float = 1.7


@dataclass
class _Job:
    submission_id: UUID
    session_id: SessionId
    problem_id: UUID
    kind: SubmissionKind
    language: Language
    source: str
    t_ms: int
    total: int
    claimed_complexity: str | None
    has_scale_tests: bool
    status: SubmissionStatus = SubmissionStatus.QUEUED


def _correctness_cases(cases: Sequence[CodeCase], kind: SubmissionKind) -> list[CodeCase]:
    """Run = visible samples; submit = hidden tests. Scale cases are never correctness cases."""
    want_hidden = kind is SubmissionKind.SUBMIT
    return [c for c in cases if c.size_class is None and c.hidden == want_hidden]


def _scale_cases(cases: Sequence[CodeCase], kind: SubmissionKind) -> list[CodeCase]:
    if kind is not SubmissionKind.SUBMIT:
        return []
    return sorted((c for c in cases if c.size_class is not None), key=lambda c: c.size_class or 0)


class CodeExecService:
    def __init__(
        self,
        *,
        gate: SessionGate,
        problems: ProblemRepository,
        submissions: SubmissionRepository,
        runner: CodeRunner,
        bus: EventBus,
        policy: ExecutionPolicy,
        clock: Callable[[], int] = monotonic_ms,
    ) -> None:
        self._gate = gate
        self._problems = problems
        self._submissions = submissions
        self._runner = runner
        self._bus = bus
        self._policy = policy
        self._clock = clock
        self._limiter = SessionRunLimiter(policy.min_interval_ms)
        self._slots = asyncio.Semaphore(policy.concurrency)

    # ---- API use cases ---------------------------------------------------------------

    async def get_problem(self, user_id: UserId, session_id: SessionId) -> ProblemView:
        await self._owned_session(user_id, session_id)
        problem_id = await self._assigned_or_raise(session_id)
        meta = await self._require_problem(problem_id)
        cases = await self._problems.list_cases(problem_id)
        samples = [
            SampleView(name=c.name, stdin=c.stdin, expected=c.expected)
            for c in cases
            if not c.hidden and c.size_class is None
        ]
        starters = [
            StarterView(language=Language(lang), code=code)
            for lang, code in sorted(meta.starter_code.items())
        ]
        return ProblemView(
            problem_id=meta.problem_id,
            slug=meta.slug,
            title=meta.title,
            statement_md=meta.statement_md,
            difficulty=meta.difficulty,
            starter_code=starters,
            samples=samples,
            time_limit_ms=meta.time_limit_ms,
            memory_limit_mb=meta.memory_limit_mb,
        )

    async def run(
        self, user_id: UserId, session_id: SessionId, language: Language, source: str
    ) -> SubmissionView:
        return await self._start(user_id, session_id, SubmissionKind.RUN, language, source)

    async def submit(
        self, user_id: UserId, session_id: SessionId, language: Language, source: str
    ) -> SubmissionView:
        return await self._start(user_id, session_id, SubmissionKind.SUBMIT, language, source)

    async def get_submission(self, user_id: UserId, submission_id: UUID) -> SubmissionView:
        record = await self._submissions.get(submission_id)
        if record is None:
            raise NotFoundError("submission not found")
        await self._owned_session(user_id, record.session_id)
        return _view(record.submission_id, record.kind, record.status, record.report)

    async def list_languages(self) -> LanguagesView:
        try:
            versions: dict[Language, str] | None = await self._runner.language_versions()
        except SandboxUnavailableError:
            logger.warning("sandbox runtimes unavailable; serving the static language list")
            versions = None
        languages = [
            LanguageView(
                language=lang,
                display_name=_DISPLAY_NAMES[lang],
                version=_UNKNOWN_VERSION if versions is None else versions[lang],
            )
            for lang in Language
            if versions is None or lang in versions
        ]
        return LanguagesView(languages=languages)

    # ---- CodeExecFacade (other modules) ----------------------------------------------

    async def assign_problem(
        self, session_id: SessionId, criteria: ProblemCriteria, now_ms: int
    ) -> AssignedProblem | None:
        problem_id = await self._problems.get_assigned(session_id)
        if problem_id is None:
            catalog = await self._problems.list_catalog()
            chosen = select_problem(
                catalog,
                session_id=session_id,
                company_slug=criteria.company_slug,
                difficulty=criteria.difficulty,
                tags=criteria.tags,
            )
            if chosen is None:
                return None
            if await self._problems.assign_if_absent(session_id, chosen.problem_id):
                self._bus.publish(
                    CodeProblemOpened(
                        session_id=session_id, problem_id=chosen.problem_id, ts_ms=now_ms
                    )
                )
                problem_id = chosen.problem_id
            else:  # lost a race with a concurrent assignment: keep theirs
                problem_id = await self._problems.get_assigned(session_id)
        if problem_id is None:
            return None
        meta = await self._problems.get_problem(problem_id)
        if meta is None:
            return None
        return AssignedProblem(
            problem_id=meta.problem_id,
            slug=meta.slug,
            title=meta.title,
            difficulty=meta.difficulty,
            expected_complexity=meta.expected_complexity,
        )

    async def list_submissions(self, session_id: SessionId) -> list[SubmissionSummary]:
        records = await self._submissions.list_for_session(session_id)
        return [
            SubmissionSummary(
                submission_id=r.submission_id,
                problem_id=r.problem_id,
                kind=r.kind,
                status=r.status,
                language=r.language.value,
                passed=r.report.passed if r.report else None,
                total=r.report.total if r.report else None,
                failing=list(r.report.failing) if r.report else [],
                t_ms=r.t_ms,
            )
            for r in records
        ]

    # ---- execution -------------------------------------------------------------------

    async def _start(
        self,
        user_id: UserId,
        session_id: SessionId,
        kind: SubmissionKind,
        language: Language,
        source: str,
    ) -> SubmissionView:
        info = await self._owned_session(user_id, session_id)
        if info.status is not SessionStatus.ACTIVE:
            raise SessionNotActiveError("session is not active")
        if info.phase is not Phase.CODING:
            raise WrongPhaseError("code can only be run during the coding phase")
        self._check_source(source)
        retry_ms = self._limiter.try_acquire(session_id, self._clock())
        if retry_ms is not None:
            raise RateLimitedError(
                "too many run/submit requests", retry_after_s=max(1, math.ceil(retry_ms / 1000))
            )

        problem_id = await self._assigned_or_raise(session_id)
        meta = await self._require_problem(problem_id)
        cases = await self._problems.list_cases(problem_id)
        job = _Job(
            submission_id=new_id(),
            session_id=session_id,
            problem_id=problem_id,
            kind=kind,
            language=language,
            source=source,
            t_ms=info.session_ms or 0,
            total=len(_correctness_cases(cases, kind)),
            claimed_complexity=info.claimed_complexity,
            has_scale_tests=bool(_scale_cases(cases, kind)),
        )
        await self._submissions.insert(_record(job, report=None))

        task = fire_and_forget(
            self._evaluate(job, meta, cases), name=f"code_exec:{job.submission_id}"
        )
        await asyncio.wait({task}, timeout=self._policy.sync_wait_s)
        if task.done():
            report = task.result()
            if report is not None:
                return _view(job.submission_id, kind, report.status, report)

        self._bus.publish(
            NoticeRaised(
                session_id=session_id,
                level="info",
                code="code_exec_slow",
                message="Evaluating your code...",
            )
        )
        return SubmissionView(
            submission_id=job.submission_id,
            kind=kind,
            status=job.status,
            passed=None,
            total=job.total,
            tests=[],
            compile_output=None,
        )

    async def _evaluate(
        self, job: _Job, meta: ProblemMeta, cases: Sequence[CodeCase]
    ) -> EvaluationReport:
        """Never raises: any failure becomes an ``execution_failed`` report, so a submission
        cannot stay queued forever."""
        job.status = SubmissionStatus.RUNNING
        try:
            report = await self._execute(job, meta, cases)
        except SandboxUnavailableError:
            logger.warning("sandbox unavailable for submission %s", job.submission_id)
            report = execution_failed_report(job.kind, total=job.total)
        except Exception:
            logger.exception("code execution crashed for submission %s", job.submission_id)
            report = execution_failed_report(job.kind, total=job.total)
        await self._finish(job, report)
        return report

    async def _execute(
        self, job: _Job, meta: ProblemMeta, cases: Sequence[CodeCase]
    ) -> EvaluationReport:
        tests = _correctness_cases(cases, job.kind)
        first, first_exec, _ = await self._run_case(job, meta, tests[0])
        if first.verdict is CaseVerdict.COMPILE_ERROR:
            # Short-circuit: a compile failure is the same for every test.
            rest = [
                CaseResult(name=c.name, hidden=c.hidden, verdict=CaseVerdict.COMPILE_ERROR)
                for c in tests[1:]
            ]
            return build_report(
                job.kind,
                [first, *rest],
                compile_output=self._compile_output(first_exec),
            )

        outcomes = [first, *(r for r, _, _ in await self._run_all(job, meta, tests[1:]))]
        scaling = None
        scale = _scale_cases(cases, job.kind)
        if scale:
            scaling = await self._measure_scaling(job, meta, scale)
        return build_report(job.kind, outcomes, scaling=scaling)

    async def _measure_scaling(
        self, job: _Job, meta: ProblemMeta, scale: Sequence[CodeCase]
    ) -> ScalingFit:
        """Sequential repeats per size (timing isolation). Prefers the sandbox's own CPU time
        for the run stage; falls back to the client-side elapsed time. A timeout is recorded at
        the run timeout and ends the measurement."""
        samples: dict[int, list[float]] = {}
        timed_out: set[int] = set()
        for case in scale:
            k = case.size_class or 0
            times: list[float] = []
            stop = False
            for _ in range(self._policy.scale_repeats):
                result, execution, elapsed = await self._run_case(job, meta, case)
                if result.verdict is CaseVerdict.TIMEOUT:
                    times.append(float(self._policy.run_timeout_ms))
                    timed_out.add(k)
                    stop = True
                    break
                if result.verdict not in (CaseVerdict.PASS, CaseVerdict.WRONG_ANSWER):
                    stop = True
                    times = []
                    break
                run = execution.run
                cpu = run.cpu_time_ms if run is not None else None
                times.append(cpu if cpu is not None else elapsed)
            if times:
                samples[k] = times
            if stop:
                break
        return fit_scaling(
            samples,
            timed_out=frozenset(timed_out),
            linear_max=self._policy.linear_max_slope,
            nlogn_max=self._policy.nlogn_max_slope,
        )

    async def _run_all(
        self, job: _Job, meta: ProblemMeta, cases: Sequence[CodeCase]
    ) -> list[tuple[CaseResult, ExecutionResult, float]]:
        if not cases:
            return []
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(self._run_case(job, meta, c)) for c in cases]
        return [t.result() for t in tasks]

    async def _run_case(
        self, job: _Job, meta: ProblemMeta, case: CodeCase
    ) -> tuple[CaseResult, ExecutionResult, float]:
        async with self._slots:
            started = time.perf_counter()
            execution = await self._runner.execute(job.language, job.source, case.stdin)
            elapsed_ms = (time.perf_counter() - started) * 1000
        verdict = judge(execution, checker=meta.checker, expected=case.expected)
        return self._case_result(case, verdict, elapsed_ms, execution), execution, elapsed_ms

    def _case_result(
        self,
        case: CodeCase,
        verdict: CaseVerdict,
        elapsed_ms: float,
        execution: ExecutionResult,
    ) -> CaseResult:
        time_ms = round(elapsed_ms)
        run = execution.run
        error_type = (
            exception_name(sanitize(run.stderr))
            if verdict is CaseVerdict.RUNTIME_ERROR and run is not None
            else None
        )
        if case.hidden:
            # Hidden I/O never leaves the service: no stdout, stderr or expected.
            return CaseResult(
                name=case.name, hidden=True, verdict=verdict, time_ms=time_ms, error_type=error_type
            )
        limit = self._policy.output_truncate_bytes
        return CaseResult(
            name=case.name,
            hidden=False,
            verdict=verdict,
            time_ms=time_ms,
            stdout=truncate_bytes(run.stdout, limit) if run is not None else None,
            stderr=truncate_bytes(run.stderr, limit) if run is not None else None,
            expected=truncate_bytes(case.expected, limit),
            error_type=error_type,
        )

    def _compile_output(self, execution: ExecutionResult) -> str | None:
        compile_stage = execution.compile
        if compile_stage is None:
            return None
        text = compile_stage.stderr or compile_stage.stdout
        return truncate_bytes(text, self._policy.output_truncate_bytes) or None

    async def _finish(self, job: _Job, report: EvaluationReport) -> None:
        job.status = report.status
        try:
            await self._submissions.save_result(_record(job, report=report))
        except Exception:
            logger.exception("failed to persist submission %s", job.submission_id)
        self._bus.publish(
            CodeEvaluated(
                session_id=job.session_id,
                submission_id=job.submission_id,
                problem_id=job.problem_id,
                kind=job.kind,
                status=report.status,
                passed=report.passed,
                total=report.total,
                failing=list(report.failing),
                llm_summary=render_code_result(
                    report,
                    claimed_complexity=job.claimed_complexity,
                    has_scale_tests=job.has_scale_tests,
                ),
                ts_ms=job.t_ms,
            )
        )

    # ---- helpers ---------------------------------------------------------------------

    async def _owned_session(self, user_id: UserId, session_id: SessionId) -> SessionGateInfo:
        info = await self._gate.get(session_id)
        if info is None or info.user_id != user_id:
            raise NotFoundError("session not found")  # 404 for other users' sessions too
        return info

    async def _assigned_or_raise(self, session_id: SessionId) -> UUID:
        problem_id = await self._problems.get_assigned(session_id)
        if problem_id is None:
            raise NoProblemAssignedError("no coding problem is assigned to this session")
        return problem_id

    async def _require_problem(self, problem_id: UUID) -> ProblemMeta:
        meta = await self._problems.get_problem(problem_id)
        if meta is None:
            raise NotFoundError("problem not found")
        return meta

    def _check_source(self, source: str) -> None:
        if len(source.encode("utf-8")) > self._policy.max_source_bytes:
            raise InvalidRequestError(f"source exceeds {self._policy.max_source_bytes} bytes")
        if "\x00" in source:
            raise InvalidRequestError("source must not contain NUL bytes")


def _record(job: _Job, *, report: EvaluationReport | None) -> SubmissionRecord:
    return SubmissionRecord(
        submission_id=job.submission_id,
        session_id=job.session_id,
        problem_id=job.problem_id,
        kind=job.kind,
        language=job.language,
        source=job.source,
        status=report.status if report is not None else job.status,
        t_ms=job.t_ms,
        report=report,
    )


def _view(
    submission_id: UUID,
    kind: SubmissionKind,
    status: SubmissionStatus,
    report: EvaluationReport | None,
) -> SubmissionView:
    if report is None:
        return SubmissionView(submission_id=submission_id, kind=kind, status=status, tests=[])
    return SubmissionView(
        submission_id=submission_id,
        kind=kind,
        status=status,
        passed=report.passed,
        total=report.total,
        tests=[
            TestOutcomeView(
                name=t.name,
                verdict=t.verdict.value,
                time_ms=t.time_ms,
                stdout=t.stdout,
                stderr=t.stderr,
                expected=t.expected,
            )
            for t in report.tests
        ],
        compile_output=report.compile_output,
    )
