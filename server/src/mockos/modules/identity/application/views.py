"""identity view models returned by IdentityService (no ORM or domain types)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.modules.identity.application.ports import ParsedResume
from mockos.shared.types import Branch, JobStatus, UserId


class _View(BaseModel):
    model_config = ConfigDict(frozen=True)


class ProfileView(_View):
    user_id: UserId
    full_name: str
    branch: Branch
    college: str | None
    graduation_year: int | None
    target_companies: list[str]
    is_admin: bool
    corpus_consent: bool
    corpus_consent_at: datetime | None
    placed_company: str | None
    access_until: datetime | None


class MeView(_View):
    user_id: UserId
    email: str | None
    profile: ProfileView | None
    onboarding_complete: bool
    has_access: bool
    access_until: datetime | None


class ProfileInput(_View):
    full_name: str
    branch: Branch
    college: str | None
    graduation_year: int | None
    target_companies: list[str]
    placed_company: str | None
    confirm_adult: bool


class ConsentView(_View):
    corpus_consent: bool
    corpus_consent_at: datetime | None


class ResumeUploadView(_View):
    resume_id: UUID
    parse_status: JobStatus


class ResumeView(_View):
    resume_id: UUID
    parse_status: JobStatus
    created_at: datetime
    parsed: ParsedResume | None
