"""code_exec ports. ``SessionGate`` is implemented in ``bootstrap.py`` over
``interview.public`` (code_exec is a leaf module and may not import interview)."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import Phase, SessionId, SessionStatus, UserId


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
