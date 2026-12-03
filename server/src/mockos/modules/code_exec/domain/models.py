"""code_exec domain models (pure: stdlib + pydantic + shared types)."""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import (
    Difficulty,
    Language,
    SessionId,
    SubmissionKind,
    SubmissionStatus,
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Checker(StrEnum):
    """Output comparison (CODE_EXECUTION.md §2). ``float`` uses a fixed 1e-6 tolerance."""

    EXACT = "exact"
    TOKENS = "tokens"
    FLOAT = "float"
    UNORDERED_LINES = "unordered_lines"


class CaseVerdict(StrEnum):
    PASS = "pass"  # noqa: S105 - verdict label, not a password
    WRONG_ANSWER = "wrong_answer"
    RUNTIME_ERROR = "runtime_error"
    TIMEOUT = "timeout"
    COMPILE_ERROR = "compile_error"


class ScaleBucket(StrEnum):
    LINEAR = "linear"
    N_LOG_N = "n_log_n"
    QUADRATIC = "quadratic"


class StageOutput(_Frozen):
    """One Piston stage (compile or run), already mapped from the sandbox response."""

    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    signal: str | None = None
    timed_out: bool = False
    cpu_time_ms: float | None = None  # Piston run-stage cpu_time (unit VERIFY), if reported


class ExecutionResult(_Frozen):
    compile: StageOutput | None = None
    run: StageOutput | None = None


class CodeCase(_Frozen):
    name: str
    stdin: str
    expected: str
    hidden: bool
    size_class: int | None = None  # k for n = 10^k (scale tests only)


class ProblemMeta(_Frozen):
    problem_id: UUID
    slug: str
    title: str
    statement_md: str
    difficulty: Difficulty
    tags: tuple[str, ...] = ()
    company_slugs: tuple[str, ...] = ()
    starter_code: dict[str, str]  # language value -> code
    time_limit_ms: int
    memory_limit_mb: int
    expected_complexity: str | None
    checker: Checker


class CaseResult(_Frozen):
    """Per-test outcome. Hidden tests never carry stdout/stderr/expected."""

    name: str
    hidden: bool
    verdict: CaseVerdict
    time_ms: int | None = None
    stdout: str | None = None
    stderr: str | None = None
    expected: str | None = None
    error_type: str | None = None  # exception class name only, for runtime_error


class ScalePoint(_Frozen):
    size_class: int
    time_ms: float  # median over repeats; a timed-out size is recorded at the run timeout
    timed_out: bool = False


class ScalingFit(_Frozen):
    slope: float | None
    bucket: ScaleBucket | None
    points: tuple[ScalePoint, ...] = ()
    lower_bound: bool = False  # a timeout was observed, so the true complexity is at least this


class EvaluationReport(_Frozen):
    kind: SubmissionKind
    status: SubmissionStatus
    passed: int
    total: int
    failing: tuple[str, ...] = ()
    tests: tuple[CaseResult, ...] = ()
    compile_output: str | None = None
    scaling: ScalingFit | None = None


class SubmissionRecord(_Frozen):
    submission_id: UUID
    session_id: SessionId
    problem_id: UUID
    kind: SubmissionKind
    language: Language
    source: str
    status: SubmissionStatus
    t_ms: int
    report: EvaluationReport | None = None
