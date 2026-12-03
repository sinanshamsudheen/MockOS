"""interview ports. Cross-module ports below are implemented by adapters in
``bootstrap.py`` (interview may not import ``voice``)."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import SessionId


class IceServerConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    urls: list[str]
    username: str | None = None
    credential: str | None = None


class IceServerProvider(Protocol):
    """Mints ephemeral TURN credentials for a session (implemented by voice)."""

    def ice_servers_for(self, session_id: SessionId) -> list[IceServerConfig]: ...
