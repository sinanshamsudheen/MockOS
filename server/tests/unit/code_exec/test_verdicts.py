"""FR-CODE-3, FR-CODE-4: per-test verdicts and submission aggregation."""

from mockos.modules.code_exec.domain.models import (
    CaseResult,
    CaseVerdict,
    Checker,
    ExecutionResult,
    StageOutput,
)
from mockos.modules.code_exec.domain.verdicts import (
    build_report,
    execution_failed_report,
    judge,
    overall_status,
)
from mockos.shared.types import SubmissionKind, SubmissionStatus


def _run(
    stdout: str = "",
    *,
    exit_code: int | None = 0,
    signal: str | None = None,
    timed_out: bool = False,
) -> ExecutionResult:
    return ExecutionResult(
        run=StageOutput(stdout=stdout, exit_code=exit_code, signal=signal, timed_out=timed_out)
    )


def test_judge_pass_and_wrong_answer() -> None:
    """FR-CODE-3: verdict is pass when the checker accepts stdout, else wrong_answer."""
    assert judge(_run("4\n"), checker=Checker.EXACT, expected="4") is CaseVerdict.PASS
    assert judge(_run("5\n"), checker=Checker.EXACT, expected="4") is CaseVerdict.WRONG_ANSWER


def test_judge_runtime_error_on_nonzero_exit_or_signal() -> None:
    assert judge(_run(exit_code=1), checker=Checker.EXACT, expected="") is CaseVerdict.RUNTIME_ERROR
    assert (
        judge(_run(exit_code=None, signal="SIGSEGV"), checker=Checker.EXACT, expected="")
        is CaseVerdict.RUNTIME_ERROR
    )


def test_judge_timeout_takes_precedence_over_exit_code() -> None:
    assert (
        judge(
            _run(exit_code=None, signal="SIGKILL", timed_out=True),
            checker=Checker.EXACT,
            expected="",
        )
        is CaseVerdict.TIMEOUT
    )


def test_judge_compile_error_wins_and_skips_run() -> None:
    result = ExecutionResult(
        compile=StageOutput(exit_code=1, stderr="error: ';' expected"),
        run=None,
    )
    assert judge(result, checker=Checker.EXACT, expected="x") is CaseVerdict.COMPILE_ERROR


def test_judge_compile_timeout_is_compile_error() -> None:
    result = ExecutionResult(compile=StageOutput(timed_out=True, exit_code=None))
    assert judge(result, checker=Checker.EXACT, expected="x") is CaseVerdict.COMPILE_ERROR


def _t(name: str, verdict: CaseVerdict) -> CaseResult:
    return CaseResult(name=name, hidden=True, verdict=verdict)


def test_overall_status_precedence() -> None:
    """FR-CODE-4: compile_error > runtime_error > timeout > ok; wrong answers stay ok."""
    assert overall_status([CaseVerdict.PASS, CaseVerdict.WRONG_ANSWER]) is SubmissionStatus.OK
    assert overall_status([CaseVerdict.TIMEOUT, CaseVerdict.PASS]) is SubmissionStatus.TIMEOUT
    assert (
        overall_status([CaseVerdict.TIMEOUT, CaseVerdict.RUNTIME_ERROR])
        is SubmissionStatus.RUNTIME_ERROR
    )
    assert (
        overall_status([CaseVerdict.COMPILE_ERROR, CaseVerdict.RUNTIME_ERROR])
        is SubmissionStatus.COMPILE_ERROR
    )


def test_build_report_counts_and_failing_names_in_order() -> None:
    tests = [
        _t("empty_array", CaseVerdict.WRONG_ANSWER),
        _t("ok_case", CaseVerdict.PASS),
        _t("single_element", CaseVerdict.RUNTIME_ERROR),
    ]
    report = build_report(SubmissionKind.SUBMIT, tests)
    assert (report.passed, report.total) == (1, 3)
    assert report.failing == ("empty_array", "single_element")
    assert report.status is SubmissionStatus.RUNTIME_ERROR


def test_execution_failed_report_has_zero_passed() -> None:
    """Piston crash/timeout at the transport level -> execution_failed (CODE_EXECUTION.md §3)."""
    report = execution_failed_report(SubmissionKind.SUBMIT, total=5)
    assert report.status is SubmissionStatus.EXECUTION_FAILED
    assert (report.passed, report.total) == (0, 5)
