"""identity ports. ``ResumeParser`` is implemented in ``bootstrap.py`` over
``agents.public.AgentsFacade.parse_resume`` (identity is a leaf module)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.identity.domain.gift import GiftCode
from mockos.modules.identity.domain.profile import Profile
from mockos.modules.identity.domain.resume import Resume
from mockos.shared.types import JobStatus, UserId


class ParsedProject(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    description: str | None = None
    tech_stack: list[str] = Field(default_factory=list)


class ParsedExperience(BaseModel):
    model_config = ConfigDict(frozen=True)

    company: str
    role: str | None = None
    duration: str | None = None
    highlights: list[str] = Field(default_factory=list)


class ParsedResume(BaseModel):
    model_config = ConfigDict(frozen=True)

    summary: str | None = None
    skills: list[str] = Field(default_factory=list)
    projects: list[ParsedProject] = Field(default_factory=list)
    experience: list[ParsedExperience] = Field(default_factory=list)


class ResumeParser(Protocol):
    async def parse(self, resume_text: str) -> ParsedResume: ...


class PdfTextExtractor(Protocol):
    async def extract_text(self, data: bytes) -> str: ...


class ResumeStorage(Protocol):
    """Private resume bucket (Supabase Storage in production)."""

    async def upload(self, path: str, data: bytes) -> None: ...

    async def remove(self, paths: list[str]) -> None: ...


class AuthAdmin(Protocol):
    """Deletes the Supabase auth user; app rows cascade in the database."""

    async def delete_user(self, user_id: UserId) -> None: ...


class ProfileRepository(Protocol):
    async def get(self, user_id: UserId) -> Profile | None: ...

    async def save_onboarding(self, profile: Profile) -> None:
        """Insert or update only the onboarding columns (never admin, consent or access)."""
        ...

    async def set_consent(
        self, user_id: UserId, corpus_consent: bool, corpus_consent_at: datetime | None
    ) -> None: ...

    async def set_access_until(self, user_id: UserId, access_until: datetime) -> None: ...

    async def touch_last_seen(self, user_id: UserId, at: datetime) -> None: ...


class ResumeRepository(Protocol):
    async def add(self, resume: Resume) -> None: ...

    async def latest_for_user(self, user_id: UserId) -> Resume | None: ...

    async def list_for_user(self, user_id: UserId) -> list[Resume]: ...

    async def set_parse_result(
        self, resume_id: UUID, status: JobStatus, parsed: dict[str, object] | None
    ) -> None:
        """No-op when the resume was replaced or deleted meanwhile."""
        ...

    async def delete_ids(self, resume_ids: list[UUID]) -> None: ...

    async def list_stale(self, cutoff: datetime) -> list[Resume]:
        """Resumes whose owner's ``last_seen_at`` is before ``cutoff`` (NULL is never stale)."""
        ...


class GiftCodeRepository(Protocol):
    async def add(self, gift_code: GiftCode) -> None: ...

    async def get_for_update(self, code: str) -> GiftCode | None: ...

    async def mark_redeemed(self, code: str, user_id: UserId, at: datetime) -> None: ...


class IdentityUnitOfWork(Protocol):
    """One transaction over the identity tables. Use as an async context manager."""

    @property
    def profiles(self) -> ProfileRepository: ...

    @property
    def resumes(self) -> ResumeRepository: ...

    @property
    def gift_codes(self) -> GiftCodeRepository: ...

    async def __aenter__(self) -> IdentityUnitOfWork: ...

    async def __aexit__(self, *exc_info: object) -> None: ...

    async def commit(self) -> None: ...


type UnitOfWorkFactory = Callable[[], IdentityUnitOfWork]
