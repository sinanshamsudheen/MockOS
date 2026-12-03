"""voice public facade: the ONLY thing other modules may import from voice.

(No module may depend on voice per the allowed graph; ``bootstrap.py`` uses this to adapt
TURN minting into interview's ``IceServerProvider`` port and to subscribe voice to events.)
"""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import SessionId


class IceServerDto(BaseModel):
    model_config = ConfigDict(frozen=True)

    urls: list[str]
    username: str | None = None
    credential: str | None = None


class VoiceFacade(Protocol):
    def mint_ice_servers(self, session_id: SessionId) -> list[IceServerDto]:
        """STUN + TURN(udp) + TURNS(tcp) with ephemeral HMAC credentials (TTL 2 h)."""
        ...

    def active_pipelines(self) -> int: ...
