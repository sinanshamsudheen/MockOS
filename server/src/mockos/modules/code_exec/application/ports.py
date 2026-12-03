"""code_exec ports. ``SessionGate`` is implemented in ``bootstrap.py`` over
``interview.public`` (code_exec is a leaf module and may not import interview).
Repositories and the sandbox runner are implemented in ``persistence`` and ``providers``."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.modules.code_exec.domain.models import (
    CodeCase,
    ExecutionResult,
    ProblemMeta,
    SubmissionRecord,
)
from mockos.modules.code_exec.domain.seeds import ProblemSeed
from mockos.shared.types import Language, Phase, SessionId, SessionStatus, UserId


class SessionGateInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    session_id: SessionId
    user_id: UserId
    status: SessionStatus
    phase: Phase | None
    session_ms: int | None
    claimed_complexity: str | None = None


class SessionGate(Protocol):
    async def get(self, session_id: SessionId) -> SessionGateInfo | None: ...


class CodeRunner(Protocol):
    """Sandbox port. ``execute`` runs ONE test (one sandbox call) and raises
    ``SandboxUnavailableError`` on transport failure, timeout or a non-2xx response."""

    async def execute(self, language: Language, source: str, stdin: str) -> ExecutionResult: ...

    async def language_versions(self) -> dict[Language, str]:
        """Installed version per supported language (raises ``SandboxUnavailableError``)."""
        ...


class ProblemRepository(Protocol):
    async def list_catalog(self) -> list[ProblemMeta]: ...

    async def get_problem(self, problem_id: UUID) -> ProblemMeta | None: ...

    async def list_cases(self, problem_id: UUID) -> list[CodeCase]: ...

    async def get_assigned(self, session_id: SessionId) -> UUID | None: ...

    async def assign_if_absent(self, session_id: SessionId, problem_id: UUID) -> bool:
        """True when a new assignment was created (False if one already existed)."""
        ...

    async def upsert_problem(self, seed: ProblemSeed) -> UUID:
        """Insert or update by slug (id stays stable) and replace its test cases."""
        ...


class SubmissionRepository(Protocol):
    async def insert(self, record: SubmissionRecord) -> None: ...

    async def save_result(self, record: SubmissionRecord) -> None: ...

    async def get(self, submission_id: UUID) -> SubmissionRecord | None: ...

    async def list_for_session(self, session_id: SessionId) -> list[SubmissionRecord]: ...
