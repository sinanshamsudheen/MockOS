"""code_exec HTTP schemas (API.md §2 code_exec, CODE_EXECUTION.md)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import Difficulty, Language, SubmissionKind, SubmissionStatus

TestVerdict = Literal["pass", "wrong_answer", "runtime_error", "timeout", "compile_error"]


class _Schema(BaseModel):
    model_config = ConfigDict(frozen=True)


class StarterCode(_Schema):
    language: Language
    code: str


class SampleTest(_Schema):
    name: str
    stdin: str
    expected: str


class ProblemResponse(_Schema):
    problem_id: UUID
    slug: str
    title: str
    statement_md: str
    difficulty: Difficulty
    starter_code: list[StarterCode]
    samples: list[SampleTest]
    time_limit_ms: int
    memory_limit_mb: int


class CodeRequest(_Schema):
    language: Language
    source: str = Field(min_length=1, max_length=65_536, description="<= 64 KB")


class TestOutcome(_Schema):
    """Per-test result. Hidden tests expose only ``name`` and ``verdict``."""

    name: str
    verdict: TestVerdict
    time_ms: int | None = None
    stdout: str | None = None  # visible samples only, truncated to 4 KB
    stderr: str | None = None  # visible samples only, truncated to 4 KB
    expected: str | None = None  # visible samples only


class SubmissionResponse(_Schema):
    submission_id: UUID
    kind: SubmissionKind
    status: SubmissionStatus = Field(
        description="``queued``/``running`` when execution exceeds 1.5 s; the final result "
        "arrives via RTVI ``code.result`` and ``GET /submissions/{id}``"
    )
    passed: int | None = None
    total: int | None = None
    tests: list[TestOutcome] = Field(default_factory=list)
    compile_output: str | None = None


class LanguageInfo(_Schema):
    language: Language
    display_name: str
    version: str


class LanguagesResponse(_Schema):
    languages: list[LanguageInfo]
