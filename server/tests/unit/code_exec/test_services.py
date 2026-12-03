"""FR-CODE-3, FR-CODE-4, FR-CODE-5, NFR-LAT-5: CodeExecService with fake runner and gate."""

import pytest

from mockos.modules.code_exec.application.errors import (
    NoProblemAssignedError,
    SessionNotActiveError,
    WrongPhaseError,
)
from mockos.modules.code_exec.application.public import ProblemCriteria
from mockos.modules.code_exec.application.services import CodeExecService
from mockos.modules.code_exec.domain.models import (
    CaseVerdict,
    ExecutionResult,
    StageOutput,
)
from mockos.shared import tasks
from mockos.shared.errors import NotFoundError, RateLimitedError
from mockos.shared.events import CodeEvaluated, CodeProblemOpened, NoticeRaised
from mockos.shared.types import (
    Difficulty,
    Language,
    Phase,
    SessionStatus,
    SubmissionKind,
    SubmissionStatus,
)

from .conftest import OTHER, OWNER, PROBLEM_ID, SESSION, Harness, make_harness, ok_execution


async def _settle() -> None:
    await tasks.supervisor().drain(grace_s=5.0)


def _events(h: Harness, kind: type) -> list[object]:
    return [e for e in h.events if isinstance(e, kind)]


async def test_run_returns_visible_results_and_publishes_code_evaluated(harness: Harness) -> None:
    """FR-CODE-3: run executes visible samples; FR-CODE-4: result is published for injection."""
    view = await harness.service.run(OWNER, SESSION, Language.PYTHON, "print(1)")
    assert view.status is SubmissionStatus.OK
    assert (view.passed, view.total) == (2, 2)
    assert {t.name for t in view.tests} == {"sample_one", "sample_two"}
    await _settle()
    [event] = _events(harness, CodeEvaluated)
    assert isinstance(event, CodeEvaluated)
    assert event.kind is SubmissionKind.RUN
    assert "<code_result>" in event.llm_summary


async def test_submit_never_exposes_hidden_io(harness: Harness) -> None:
    """FR-CODE-4: hidden inputs/outputs are not in the response, the store, or the block."""

    def wrong(_lang: Language, _src: str, stdin: str) -> ExecutionResult:
        return ok_execution("WRONG")

    h = make_harness(behaviour=wrong)
    view = await h.service.submit(OWNER, SESSION, Language.PYTHON, "x")
    assert view.status is SubmissionStatus.OK
    assert (view.passed, view.total) == (0, 2)  # submit runs the hidden tests only
    for test in view.tests:
        assert test.stdout is None
        assert test.expected is None
        assert test.stderr is None
    await _settle()
    [event] = _events(h, CodeEvaluated)
    assert isinstance(event, CodeEvaluated)
    assert "SECRET" not in event.llm_summary
    assert "secret_big" in event.failing or "secret_empty" in event.failing
    stored = next(iter(h.submissions.records.values()))
    assert stored.report is not None
    assert all(t.stdout is None and t.expected is None for t in stored.report.tests if t.hidden)


async def test_slow_execution_returns_queued_and_finishes_in_background() -> None:
    """NFR-LAT-5, FR-CODE-5: beyond sync_wait_s the caller gets queued/running; result follows."""
    h = make_harness(sync_wait_s=0.01, delay_s=0.2)
    view = await h.service.submit(OWNER, SESSION, Language.PYTHON, "x")
    assert view.status in (SubmissionStatus.QUEUED, SubmissionStatus.RUNNING)
    assert view.tests == []
    await _settle()
    notices = [n for n in _events(h, NoticeRaised) if isinstance(n, NoticeRaised)]
    assert [n.code for n in notices] == ["code_exec_slow"]
    stored = h.submissions.records[view.submission_id]
    assert stored.status is SubmissionStatus.OK
    assert len(_events(h, CodeEvaluated)) == 1


async def test_wrong_phase_is_rejected_for_run_and_submit() -> None:
    """FR-CODE-3: execution is only allowed during the coding phase."""
    h = make_harness()
    h.set_phase(Phase.DSA)
    with pytest.raises(WrongPhaseError):
        await h.service.run(OWNER, SESSION, Language.PYTHON, "x")
    with pytest.raises(WrongPhaseError):
        await h.service.submit(OWNER, SESSION, Language.PYTHON, "x")


async def test_inactive_session_is_rejected() -> None:
    h = make_harness()
    h.set_phase(Phase.CODING, status=SessionStatus.ENDED)
    with pytest.raises(SessionNotActiveError):
        await h.service.submit(OWNER, SESSION, Language.PYTHON, "x")


async def test_other_users_session_is_not_found(harness: Harness) -> None:
    """Ownership: another user's session behaves like a missing one (404)."""
    with pytest.raises(NotFoundError):
        await harness.service.run(OTHER, SESSION, Language.PYTHON, "x")
    with pytest.raises(NotFoundError):
        await harness.service.get_problem(OTHER, SESSION)


async def test_submission_read_is_owner_only(harness: Harness) -> None:
    view = await harness.service.submit(OWNER, SESSION, Language.PYTHON, "x")
    assert (await harness.service.get_submission(OWNER, view.submission_id)).status is not None
    with pytest.raises(NotFoundError):
        await harness.service.get_submission(OTHER, view.submission_id)


async def test_second_run_inside_interval_is_rate_limited(harness: Harness) -> None:
    """FR-CODE-5: at most one run/submit per CODE_MIN_INTERVAL_S per session."""
    harness.clock[0] = 10_000
    await harness.service.run(OWNER, SESSION, Language.PYTHON, "x")
    harness.clock[0] = 10_500
    with pytest.raises(RateLimitedError) as info:
        await harness.service.submit(OWNER, SESSION, Language.PYTHON, "x")
    assert info.value.retry_after_s == 2  # 1500 ms remaining, rounded up
    harness.clock[0] = 12_000
    await harness.service.submit(OWNER, SESSION, Language.PYTHON, "x")


async def test_compile_error_short_circuits_remaining_tests() -> None:
    compile_fail = ExecutionResult(compile=StageOutput(exit_code=1, stderr="main.c:1: error"))
    h = make_harness(behaviour=lambda *_: compile_fail)
    view = await h.service.submit(OWNER, SESSION, Language.C, "int")
    assert view.status is SubmissionStatus.COMPILE_ERROR
    assert {t.verdict for t in view.tests} == {CaseVerdict.COMPILE_ERROR.value}
    assert len(h.runner.calls) == 1  # only the first test was executed
    assert view.compile_output == "main.c:1: error"


async def test_sandbox_down_yields_execution_failed_and_still_publishes() -> None:
    """Piston crash -> execution_failed; the submission never stays queued."""
    h = make_harness(fail=True)
    view = await h.service.submit(OWNER, SESSION, Language.PYTHON, "x")
    assert view.status is SubmissionStatus.EXECUTION_FAILED
    await _settle()
    [event] = _events(h, CodeEvaluated)
    assert isinstance(event, CodeEvaluated)
    assert (event.passed, event.total) == (0, 2)
    assert h.submissions.records[view.submission_id].status is SubmissionStatus.EXECUTION_FAILED


async def test_run_without_assigned_problem_is_conflict() -> None:
    h = make_harness()
    h.problems.assignments.clear()
    with pytest.raises(NoProblemAssignedError):
        await h.service.run(OWNER, SESSION, Language.PYTHON, "x")


async def test_oversized_or_nul_source_is_rejected(harness: Harness) -> None:
    from mockos.shared.errors import InvalidRequestError

    with pytest.raises(InvalidRequestError):
        await harness.service.run(OWNER, SESSION, Language.PYTHON, "x" * 70_000)
    with pytest.raises(InvalidRequestError):
        await harness.service.run(OWNER, SESSION, Language.PYTHON, "a\x00b")


async def test_get_problem_exposes_visible_samples_only(harness: Harness) -> None:
    """FR-CODE-1, FR-CODE-3: the candidate sees statement, starter code and visible samples."""
    view = await harness.service.get_problem(OWNER, SESSION)
    assert [s.name for s in view.samples] == ["sample_one", "sample_two"]
    assert "SECRET" not in view.model_dump_json()
    assert {s.language for s in view.starter_code} == set(Language)


async def test_assign_problem_is_idempotent_and_publishes_once() -> None:
    """FR-CODE-1: assignment is idempotent per session; CodeProblemOpened fires once."""
    h = make_harness()
    h.problems.assignments.clear()
    criteria = ProblemCriteria(difficulty=Difficulty.EASY)
    first = await h.service.assign_problem(SESSION, criteria, now_ms=5)
    again = await h.service.assign_problem(SESSION, criteria, now_ms=9)
    assert first is not None
    assert again == first
    assert first.problem_id == PROBLEM_ID
    await _settle()
    assert len(_events(h, CodeProblemOpened)) == 1


async def test_assign_problem_returns_none_without_match() -> None:
    h = make_harness()
    h.problems.assignments.clear()
    assert await h.service.assign_problem(SESSION, ProblemCriteria(tags=["graphs"]), 0) is None


async def test_languages_fall_back_to_static_list_when_sandbox_is_down() -> None:
    """FR-CODE-2: /languages still answers when Piston is unreachable."""
    h = make_harness()
    h.runner.versions_fail = True
    view = await h.service.list_languages()
    assert {lang.language for lang in view.languages} == set(Language)
    assert {lang.version for lang in view.languages} == {"unknown"}


async def test_list_submissions_reports_failing_names() -> None:
    def wrong(_l: Language, _s: str, _stdin: str) -> ExecutionResult:
        return ok_execution("nope")

    h = make_harness(behaviour=wrong)
    await h.service.submit(OWNER, SESSION, Language.PYTHON, "x")
    [summary] = await h.service.list_submissions(SESSION)
    assert summary.kind is SubmissionKind.SUBMIT
    assert summary.failing
    assert summary.total == 2


async def test_session_gate_missing_is_not_found(harness: Harness) -> None:
    harness.gate.sessions.clear()
    with pytest.raises(NotFoundError):
        await harness.service.get_problem(OWNER, SESSION)


async def test_scaling_uses_sandbox_cpu_time_and_reports_quadratic() -> None:
    """FR-CODE-4: submit measures the scale tests (sandbox CPU time) and the block reports it."""
    from mockos.modules.code_exec.domain.models import CodeCase, StageOutput

    def quadratic(_lang: Language, _src: str, stdin: str) -> ExecutionResult:
        n = int(stdin)
        cpu_ms = (n / 100) ** 2 * 4.0  # 4 ms at n=1e2, 400 ms at 1e3, 40 s at 1e4
        return ExecutionResult(run=StageOutput(stdout="ok", exit_code=0, cpu_time_ms=cpu_ms))

    h = make_harness(behaviour=quadratic)
    h.problems.cases[PROBLEM_ID] = [
        CodeCase(name="hidden_one", stdin="1", expected="ok", hidden=True),
        CodeCase(name="n1e2", stdin="100", expected="ok", hidden=True, size_class=2),
        CodeCase(name="n1e3", stdin="1000", expected="ok", hidden=True, size_class=3),
        CodeCase(name="n1e4", stdin="10000", expected="ok", hidden=True, size_class=4),
    ]
    await h.service.submit(OWNER, SESSION, Language.PYTHON, "x")
    await _settle()
    [event] = _events(h, CodeEvaluated)
    assert isinstance(event, CodeEvaluated)
    assert "OBSERVED_SCALING: roughly quadratic or worse" in event.llm_summary


def test_service_and_client_satisfy_their_protocols() -> None:
    """Wiring contract: the service is a CodeExecFacade and the Piston client a CodeRunner."""
    from mockos.modules.code_exec.application.ports import CodeRunner
    from mockos.modules.code_exec.application.public import CodeExecFacade
    from mockos.modules.code_exec.providers.piston import PistonClient

    def as_facade(service: CodeExecService) -> CodeExecFacade:
        return service

    def as_runner(client: PistonClient) -> CodeRunner:
        return client

    assert as_facade is not None
    assert as_runner is not None
