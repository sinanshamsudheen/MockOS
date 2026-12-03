"""interview ports. Cross-module ports below are implemented by adapters in
``bootstrap.py`` (interview may not import ``voice``); persistence ports are implemented by
``interview.persistence``."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import (
    Branch,
    FocusTopic,
    InterviewMode,
    Phase,
    SessionId,
    SessionStatus,
    Speaker,
    UserId,
)


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True)


class IceServerConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    urls: list[str]
    username: str | None = None
    credential: str | None = None


class IceServerProvider(Protocol):
    """Mints ephemeral TURN credentials for a session (implemented by voice)."""

    def ice_servers_for(self, session_id: SessionId) -> list[IceServerConfig]: ...


class SessionRecord(_Record):
    id: SessionId
    user_id: UserId
    mode: InterviewMode
    focus_topic: FocusTopic | None
    company_slug: str | None
    branch: Branch
    status: SessionStatus
    config: dict[str, object]
    started_at: datetime | None
    ended_at: datetime | None
    duration_ms: int | None
    latency_stats: dict[str, object] | None
    corpus_eligible: bool
    created_at: datetime


class CheckpointRecord(_Record):
    session_id: SessionId
    version: int
    state: dict[str, object]
    updated_at: datetime


class TranscriptRow(_Record):
    seq: int
    speaker: Speaker
    text: str
    start_ms: int
    end_ms: int
    interrupted: bool
    phase: Phase
    words: bytes | None = None


class SessionRepository(Protocol):
    async def insert(self, record: SessionRecord) -> None: ...

    async def get(self, session_id: SessionId) -> SessionRecord | None: ...

    async def list_page(
        self, user_id: UserId, limit: int, after: tuple[datetime, UUID] | None
    ) -> list[SessionRecord]:
        """Newest first. ``after`` is the (created_at, id) keyset of the last row seen."""
        ...

    async def count_created_since(self, user_id: UserId, since: datetime) -> int: ...

    async def update_lifecycle(self, record: SessionRecord) -> None:
        """Persist status, timings, config snapshot and latency stats of an existing session."""
        ...

    async def delete(self, session_id: SessionId) -> None: ...

    async def mark_stale_active_interrupted(self) -> int: ...

    async def list_recent(self, limit: int) -> list[SessionRecord]: ...


class CheckpointRepository(Protocol):
    async def upsert_if_newer(self, record: CheckpointRecord) -> None:
        """Insert, or replace when ``record.version >= stored.version`` (``>=``: the final
        checkpoint at end/interrupt shares the last turn's version but must refresh updated_at)."""
        ...

    async def get(self, session_id: SessionId) -> CheckpointRecord | None: ...

    async def delete_for_sessions_ended_before(self, cutoff: datetime) -> int: ...


class TranscriptRepository(Protocol):
    async def insert_many(self, session_id: SessionId, rows: list[TranscriptRow]) -> None:
        """Idempotent on ``(session_id, seq)``."""
        ...

    async def list_for_session(self, session_id: SessionId) -> list[TranscriptRow]: ...
