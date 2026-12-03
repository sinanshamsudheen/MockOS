"""identity public facade: the ONLY thing other modules may import from identity."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import Branch, UserId


class CandidateContext(BaseModel):
    """What the interview needs about a candidate at session start."""

    model_config = ConfigDict(frozen=True)

    user_id: UserId
    first_name: str
    branch: Branch
    target_companies: list[str]
    corpus_consent: bool
    placed_company: str | None
    has_access: bool
    access_until: datetime | None
    is_admin: bool
    resume_summary: str | None  # short CandidateProfile summary for prompts (wrapped as data)


class IdentityFacade(Protocol):
    async def get_candidate_context(self, user_id: UserId) -> CandidateContext | None:
        """``None`` when the user has not completed onboarding."""
        ...

    async def is_admin(self, user_id: UserId) -> bool: ...

    async def first_name(self, user_id: UserId) -> str | None: ...

    async def issue_gift_code(self, issuer_id: UserId, contribution_id: UUID) -> str:
        """Create a gift code for an accepted contribution (FR-CORP-4)."""
        ...

    async def delete_account(self, user_id: UserId) -> None:
        """Delete storage files, then the auth user (cascades app rows)."""
        ...
