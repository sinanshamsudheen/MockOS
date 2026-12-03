"""Application-layer response views. The api layer maps these onto its HTTP schemas
(``api`` may not import domain). Field names mirror ``api/schemas.py``."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import Difficulty, Language, SubmissionKind, SubmissionStatus


class _View(BaseModel):
    model_config = ConfigDict(frozen=True)


class StarterView(_View):
    language: Language
    code: str


class SampleView(_View):
    name: str
    stdin: str
    expected: str


class ProblemView(_View):
    problem_id: UUID
    slug: str
    title: str
    statement_md: str
    difficulty: Difficulty
    starter_code: list[StarterView]
    samples: list[SampleView]
    time_limit_ms: int
    memory_limit_mb: int


class TestOutcomeView(_View):
    name: str
    verdict: str
    time_ms: int | None = None
    stdout: str | None = None
    stderr: str | None = None
    expected: str | None = None


class SubmissionView(_View):
    submission_id: UUID
    kind: SubmissionKind
    status: SubmissionStatus
    passed: int | None = None
    total: int | None = None
    tests: list[TestOutcomeView]
    compile_output: str | None = None


class LanguageView(_View):
    language: Language
    display_name: str
    version: str


class LanguagesView(_View):
    languages: list[LanguageView]
