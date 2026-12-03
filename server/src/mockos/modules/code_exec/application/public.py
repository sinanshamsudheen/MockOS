"""code_exec public facade: the ONLY thing other modules may import from code_exec."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import Difficulty, SessionId, SubmissionKind, SubmissionStatus


class _Dto(BaseModel):
    model_config = ConfigDict(frozen=True)


class ProblemCriteria(_Dto):
    company_slug: str | None = None
    difficulty: Difficulty | None = None
    tags: list[str] = []


class AssignedProblem(_Dto):
    problem_id: UUID
    slug: str
    title: str
    difficulty: Difficulty
    expected_complexity: str | None


class SubmissionSummary(_Dto):
    submission_id: UUID
    problem_id: UUID
    kind: SubmissionKind
    status: SubmissionStatus
    language: str
    passed: int | None
    total: int | None
    failing: list[str]
    t_ms: int


class CodeExecFacade(Protocol):
    async def assign_problem(
        self, session_id: SessionId, criteria: ProblemCriteria, now_ms: int
    ) -> AssignedProblem | None:
        """Pick (idempotently) the session's coding problem and publish
        ``CodeProblemOpened``. ``None`` when no problem matches."""
        ...

    async def list_submissions(self, session_id: SessionId) -> list[SubmissionSummary]: ...
