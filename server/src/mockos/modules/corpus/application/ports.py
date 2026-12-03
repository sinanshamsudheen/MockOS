"""corpus ports. ``GiftCodeIssuer`` is implemented in ``bootstrap.py`` over
``identity.public`` (corpus may only import ``agents``)."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from mockos.shared.types import UserId


class GiftCodeIssuer(Protocol):
    async def issue(self, issuer_id: UserId, contribution_id: UUID) -> str: ...
