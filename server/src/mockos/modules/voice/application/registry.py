"""Tracked session pipelines: one runtime per session, indexed by WebRTC ``pc_id``."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from mockos.modules.voice.application.ports import SessionRuntime
from mockos.shared.types import SessionId, UserId


@dataclass
class ActivePipeline:
    session_id: SessionId
    user_id: UserId
    pc_id: str
    runtime: SessionRuntime
    task: asyncio.Task[object] | None = None


class SessionPipelines:
    def __init__(self) -> None:
        self._by_session: dict[SessionId, ActivePipeline] = {}
        self._session_by_pc: dict[str, SessionId] = {}

    def __len__(self) -> int:
        return len(self._by_session)

    def add(self, active: ActivePipeline) -> None:
        self._by_session[active.session_id] = active
        self._session_by_pc[active.pc_id] = active.session_id

    def all(self) -> list[ActivePipeline]:
        return list(self._by_session.values())

    def get(self, session_id: SessionId) -> ActivePipeline | None:
        return self._by_session.get(session_id)

    def by_pc(self, pc_id: str) -> ActivePipeline | None:
        session_id = self._session_by_pc.get(pc_id)
        return None if session_id is None else self._by_session.get(session_id)

    def remove(self, session_id: SessionId) -> ActivePipeline | None:
        active = self._by_session.pop(session_id, None)
        if active is not None:
            self._session_by_pc.pop(active.pc_id, None)
        return active

    def discard_runtime(self, session_id: SessionId, runtime: SessionRuntime) -> None:
        """Drop the entry only if it still points at ``runtime`` (task finished)."""
        active = self._by_session.get(session_id)
        if active is not None and active.runtime is runtime:
            self.remove(session_id)
