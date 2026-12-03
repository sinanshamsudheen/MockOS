"""Profile, onboarding, access-window and corpus-consent rules (pure; no I/O).

Access rule (docs/OPEN_QUESTIONS.md OQ-1): ``access_until`` NULL means default access;
a date in the past means access has expired; a future date means access is active.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import Branch, UserId


class OnboardingRuleError(ValueError):
    """An onboarding input breaks a domain rule (e.g. adult confirmation missing)."""


class Profile(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: UserId
    full_name: str
    branch: Branch
    college: str | None = None
    graduation_year: int | None = None
    target_companies: list[str] = Field(default_factory=list)
    placed_company: str | None = None
    is_admin: bool = False
    corpus_consent: bool = False
    corpus_consent_at: datetime | None = None
    access_until: datetime | None = None
    adult_confirmed_at: datetime | None = None
    last_seen_at: datetime | None = None


def onboarding_complete(profile: Profile | None) -> bool:
    """A profile counts as onboarded only once the 18+ confirmation is recorded."""
    return profile is not None and profile.adult_confirmed_at is not None


def has_access(access_until: datetime | None, now: datetime) -> bool:
    """NULL = default access; otherwise access lasts while ``now`` is before ``access_until``."""
    return access_until is None or access_until > now


def apply_onboarding(
    existing: Profile | None,
    *,
    user_id: UserId,
    full_name: str,
    branch: Branch,
    college: str | None,
    graduation_year: int | None,
    target_companies: list[str],
    placed_company: str | None,
    adult_confirmed: bool,
    now: datetime,
) -> Profile:
    """Create or update onboarding fields. Admin flag, consent and access are preserved."""
    if not adult_confirmed:
        raise OnboardingRuleError("adult confirmation is required")
    if existing is None:
        return Profile(
            user_id=user_id,
            full_name=full_name,
            branch=branch,
            college=college,
            graduation_year=graduation_year,
            target_companies=list(target_companies),
            placed_company=placed_company,
            adult_confirmed_at=now,
        )
    return existing.model_copy(
        update={
            "full_name": full_name,
            "branch": branch,
            "college": college,
            "graduation_year": graduation_year,
            "target_companies": list(target_companies),
            "placed_company": placed_company,
            "adult_confirmed_at": now,
        }
    )


def apply_consent(profile: Profile, *, corpus_consent: bool, now: datetime) -> Profile:
    """Grant or revoke corpus consent. The grant timestamp survives repeated grants."""
    if not corpus_consent:
        return profile.model_copy(update={"corpus_consent": False, "corpus_consent_at": None})
    if profile.corpus_consent and profile.corpus_consent_at is not None:
        return profile
    return profile.model_copy(update={"corpus_consent": True, "corpus_consent_at": now})
