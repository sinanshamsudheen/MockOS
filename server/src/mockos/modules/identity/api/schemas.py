"""identity HTTP schemas (API.md §2 identity)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import Branch, JobStatus


class _Schema(BaseModel):
    model_config = ConfigDict(frozen=True)


class Profile(_Schema):
    user_id: UUID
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


class AccessWindow(_Schema):
    has_access: bool
    access_until: datetime | None = Field(description="null = default access")


class MeResponse(_Schema):
    user_id: UUID
    email: str | None
    profile: Profile | None
    onboarding_complete: bool
    access: AccessWindow


class ProfileUpdateRequest(_Schema):
    full_name: str = Field(min_length=1, max_length=200)
    branch: Branch
    college: str | None = Field(default=None, max_length=200)
    graduation_year: int | None = Field(default=None, ge=1990, le=2100)
    target_companies: list[str] = Field(default_factory=list, max_length=20)
    placed_company: str | None = Field(default=None, max_length=100)
    confirm_adult: bool = Field(description="User confirms they are 18+ (SECURITY.md §7)")


class ConsentUpdateRequest(_Schema):
    corpus_consent: bool


class ConsentResponse(_Schema):
    corpus_consent: bool
    corpus_consent_at: datetime | None


class ResumeUploadResponse(_Schema):
    resume_id: UUID
    parse_status: JobStatus


class Project(_Schema):
    name: str
    description: str | None = None
    tech_stack: list[str] = Field(default_factory=list)


class Experience(_Schema):
    company: str
    role: str | None = None
    duration: str | None = None
    highlights: list[str] = Field(default_factory=list)


class CandidateProfile(_Schema):
    summary: str | None = None
    skills: list[str] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)


class ResumeResponse(_Schema):
    resume_id: UUID
    parse_status: JobStatus
    created_at: datetime
    parsed: CandidateProfile | None


class DeleteAccountRequest(_Schema):
    confirm: Literal["DELETE"]


class GiftRedeemRequest(_Schema):
    code: str = Field(min_length=6, max_length=32)


class GiftRedeemResponse(_Schema):
    access_until: datetime
