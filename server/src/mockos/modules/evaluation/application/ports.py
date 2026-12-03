"""evaluation ports. Cross-module ports are implemented in ``bootstrap.py`` over
``interview.public`` / ``identity.public`` / ``corpus.public`` (evaluation may only import
``agents``)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import Branch, InterviewMode, SessionId, SessionStatus, UserId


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
