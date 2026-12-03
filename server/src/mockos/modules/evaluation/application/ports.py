"""evaluation ports. Cross-module ports are implemented in ``bootstrap.py`` over
``interview.public`` / ``identity.public`` / ``corpus.public`` (evaluation may only import
``agents``). Repository ports are implemented in ``persistence/repositories.py``."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from mockos.modules.agents.application import public as agents_pub
from mockos.modules.evaluation.domain.models import ThoughtEntry, TurnScore
from mockos.modules.evaluation.domain.report import ReportRecord
from mockos.shared.types import Branch, InterviewMode, JobStatus, SessionId, SessionStatus, UserId


class EvaluatorAgents(Protocol):
    """The structured agents this module calls (satisfied by ``agents`` public facade)."""

    async def score_turn(self, data: agents_pub.TurnScoreInput) -> agents_pub.TurnScoreResult: ...

    async def explain_thought(
        self, data: agents_pub.ThoughtExplainInput
    ) -> agents_pub.ThoughtExplanation: ...

    async def write_report(
        self, data: agents_pub.ReportWriterInput
    ) -> agents_pub.ReportNarrativeResult: ...


class SessionMeta(BaseModel):
    model_config = ConfigDict(frozen=True)

    session_id: SessionId
    user_id: UserId
    mode: InterviewMode
    company_slug: str | None
    branch: Branch
    status: SessionStatus
    created_at: datetime


class SessionDirectory(Protocol):
    async def get(self, session_id: SessionId) -> SessionMeta | None: ...


class CandidateNames(Protocol):
    async def first_name(self, user_id: UserId) -> str | None: ...


class CompanyBaselines(Protocol):
    async def radar_baseline(self, company_slug: str | None) -> dict[str, float]:
        """Six-axis baseline for the company profile (generic baseline when ``None``)."""
        ...


class TurnScoreStore(Protocol):
    async def upsert(self, score: TurnScore) -> None: ...

    async def list_for_session(self, session_id: SessionId) -> list[TurnScore]: ...


class ThoughtStore(Protocol):
    async def add(self, entries: Sequence[ThoughtEntry]) -> None: ...

    async def list_for_session(self, session_id: SessionId) -> list[ThoughtEntry]: ...


class ReportStore(Protocol):
    async def save_pending(self, session_id: SessionId) -> None:
        """Insert a pending row, or reset an existing one to pending (keeps share columns)."""
        ...

    async def set_status(self, session_id: SessionId, status: JobStatus) -> None: ...

    async def save_result(self, record: ReportRecord) -> None:
        """Store generated content and status; share columns are untouched."""
        ...

    async def get(self, session_id: SessionId) -> ReportRecord | None: ...

    async def get_by_share_token(self, token: str) -> ReportRecord | None: ...

    async def set_share(
        self, session_id: SessionId, token: str | None, shared_at: datetime | None
    ) -> None: ...
