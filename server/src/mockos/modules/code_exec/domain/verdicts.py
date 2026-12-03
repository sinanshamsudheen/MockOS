"""Per-test verdicts and submission aggregation (CODE_EXECUTION.md §3)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from mockos.modules.code_exec.domain.checkers import matches
from mockos.modules.code_exec.domain.models import (
    CaseResult,
    CaseVerdict,
    Checker,
    EvaluationReport,
    ExecutionResult,
    ScalingFit,
)
from mockos.shared.types import SubmissionKind, SubmissionStatus


def judge(result: ExecutionResult, *, checker: Checker, expected: str) -> CaseVerdict:
    """Map one sandbox execution to a verdict. Compile failures win, then timeouts."""
    compile_stage = result.compile
    if compile_stage is not None and (compile_stage.timed_out or compile_stage.exit_code != 0):
        return CaseVerdict.COMPILE_ERROR
    run = result.run
    if run is None:
        return CaseVerdict.RUNTIME_ERROR
    if run.timed_out:
        return CaseVerdict.TIMEOUT
    if run.exit_code != 0 or run.signal is not None:
        return CaseVerdict.RUNTIME_ERROR
    return CaseVerdict.PASS if matches(checker, expected, run.stdout) else CaseVerdict.WRONG_ANSWER


def overall_status(verdicts: Iterable[CaseVerdict]) -> SubmissionStatus:
    """Precedence: compile_error > runtime_error > timeout > ok (wrong answers are still ok)."""
    seen = set(verdicts)
    if CaseVerdict.COMPILE_ERROR in seen:
        return SubmissionStatus.COMPILE_ERROR
    if CaseVerdict.RUNTIME_ERROR in seen:
        return SubmissionStatus.RUNTIME_ERROR
    if CaseVerdict.TIMEOUT in seen:
        return SubmissionStatus.TIMEOUT
    return SubmissionStatus.OK


def build_report(
    kind: SubmissionKind,
    tests: Sequence[CaseResult],
    *,
    compile_output: str | None = None,
    scaling: ScalingFit | None = None,
) -> EvaluationReport:
    failing = tuple(t.name for t in tests if t.verdict is not CaseVerdict.PASS)
    return EvaluationReport(
        kind=kind,
        status=overall_status(t.verdict for t in tests),
        passed=sum(1 for t in tests if t.verdict is CaseVerdict.PASS),
        total=len(tests),
        failing=failing,
        tests=tuple(tests),
        compile_output=compile_output,
        scaling=scaling,
    )


def execution_failed_report(
    kind: SubmissionKind, total: int, tests: Sequence[CaseResult] = ()
) -> EvaluationReport:
    return EvaluationReport(
        kind=kind,
        status=SubmissionStatus.EXECUTION_FAILED,
        passed=0,
        total=total,
        failing=tuple(t.name for t in tests if t.verdict is not CaseVerdict.PASS),
        tests=tuple(tests),
    )
