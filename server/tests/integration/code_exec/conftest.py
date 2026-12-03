"""Integration fixtures for code_exec: DB helpers on the migrated Postgres."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from mockos.modules.code_exec.application.ports import SessionGateInfo
from mockos.shared.db import SessionFactory
from mockos.shared.types import (
    Branch,
    InterviewMode,
    Phase,
    SessionId,
    SessionStatus,
    UserId,
    new_id,
)

SEEDS_ROOT = Path(__file__).resolve().parents[3] / "seeds" / "problems"


class DbGate:
    """``SessionGate`` for tests: owner/status/phase are set explicitly per session."""

    def __init__(self) -> None:
        self.sessions: dict[SessionId, SessionGateInfo] = {}

    async def get(self, session_id: SessionId) -> SessionGateInfo | None:
        return self.sessions.get(session_id)

    def put(
        self,
        session_id: SessionId,
        user_id: UserId,
        *,
        status: SessionStatus = SessionStatus.ACTIVE,
        phase: Phase | None = Phase.CODING,
    ) -> None:
        self.sessions[session_id] = SessionGateInfo(
            session_id=session_id,
            user_id=user_id,
            status=status,
            phase=phase,
            session_ms=1000,
        )


async def insert_session(sf: SessionFactory, user_id: UserId) -> SessionId:
    """Insert a real ``app.interview_sessions`` row (FK target for code_exec tables)."""
    session_id = SessionId(new_id())
    async with sf() as s:
        await s.execute(
            text(
                "INSERT INTO app.interview_sessions (id, user_id, mode, branch, status, config) "
                "VALUES (:id, :uid, :mode, :branch, 'active', '{}'::jsonb)"
            ),
            {
                "id": session_id,
                "uid": user_id,
                "mode": InterviewMode.FULL_PANEL.value,
                "branch": Branch.CS.value,
            },
        )
        await s.commit()
    return session_id
