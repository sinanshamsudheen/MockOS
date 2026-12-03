"""TURN REST credentials and ICE server list (VOICE_PIPELINE.md §8, SECURITY.md §6).

coturn ``use-auth-secret`` scheme: ``username = "<expiry_unix>:<session_id>"`` and
``credential = base64(HMAC-SHA1(secret, username))``. Pure: time is passed in.
"""

from __future__ import annotations

import base64
import hashlib
import hmac

from pydantic import BaseModel, ConfigDict


class TurnCredential(BaseModel):
    model_config = ConfigDict(frozen=True)

    username: str
    credential: str


class IceServerSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    urls: tuple[str, ...]
    username: str | None = None
    credential: str | None = None


def turn_rest_credentials(*, secret: str, session_id: str, expires_at_unix: int) -> TurnCredential:
    username = f"{expires_at_unix}:{session_id}"
    digest = hmac.new(secret.encode(), username.encode(), hashlib.sha1).digest()
    return TurnCredential(username=username, credential=base64.b64encode(digest).decode())


def build_ice_servers(
    *,
    host: str,
    turn_port: int,
    turns_port: int,
    secret: str,
    session_id: str,
    now_unix: int,
    ttl_s: int,
) -> list[IceServerSpec]:
    cred = turn_rest_credentials(
        secret=secret, session_id=session_id, expires_at_unix=now_unix + ttl_s
    )
    return [
        IceServerSpec(urls=(f"stun:{host}:{turn_port}",)),
        IceServerSpec(
            urls=(f"turn:{host}:{turn_port}?transport=udp",),
            username=cred.username,
            credential=cred.credential,
        ),
        IceServerSpec(
            urls=(f"turns:{host}:{turns_port}?transport=tcp",),
            username=cred.username,
            credential=cred.credential,
        ),
    ]
