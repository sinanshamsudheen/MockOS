"""TURN minting for ``interview``'s ``IceServerProvider`` (VOICE_PIPELINE.md §8)."""

from __future__ import annotations

from dataclasses import dataclass

from mockos.modules.voice.application.public import IceServerDto
from mockos.modules.voice.domain.turn import build_ice_servers
from mockos.shared.types import SessionId


@dataclass(frozen=True)
class TurnConfig:
    host: str
    turn_port: int
    turns_port: int
    ttl_s: int
    secret: str | None  # None: STUN only (local development without coturn)


def mint_ice_servers(
    config: TurnConfig, session_id: SessionId, now_unix: int
) -> list[IceServerDto]:
    if config.secret is None:
        return [IceServerDto(urls=[f"stun:{config.host}:{config.turn_port}"])]
    specs = build_ice_servers(
        host=config.host,
        turn_port=config.turn_port,
        turns_port=config.turns_port,
        secret=config.secret,
        session_id=str(session_id),
        now_unix=now_unix,
        ttl_s=config.ttl_s,
    )
    return [
        IceServerDto(urls=list(s.urls), username=s.username, credential=s.credential) for s in specs
    ]
