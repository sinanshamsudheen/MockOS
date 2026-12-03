"""Profile, onboarding, access-window and consent rules (FR-ACC-2, FR-ACC-3, FR-ACC-5 via OQ-1)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from mockos.modules.identity.domain.profile import (
    OnboardingRuleError,
    Profile,
    apply_consent,
    apply_onboarding,
    has_access,
    onboarding_complete,
)
from mockos.shared.types import Branch, UserId, new_id

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


def _onboard(existing: Profile | None = None, *, adult: bool = True) -> Profile:
    return apply_onboarding(
        existing,
        user_id=UserId(new_id()),
        full_name="Asha Rao",
        branch=Branch.CS,
        college="Some College",
        graduation_year=2027,
        target_companies=["acme"],
        placed_company=None,
        adult_confirmed=adult,
        now=NOW,
    )


def test_fr_acc_2_onboarding_requires_no_profile_and_completes_with_adult_confirmation() -> None:
    """FR-ACC-2: no profile is not onboarded; a confirmed profile is."""
    assert onboarding_complete(None) is False
    profile = _onboard()
    assert onboarding_complete(profile) is True
    assert profile.adult_confirmed_at == NOW


def test_fr_acc_2_adult_confirmation_is_mandatory() -> None:
    """FR-ACC-2 / NFR-PRIV-1: no profile without the 18+ confirmation (SECURITY.md §7)."""
    with pytest.raises(OnboardingRuleError):
        _onboard(adult=False)


def test_fr_acc_2_update_keeps_admin_consent_and_access() -> None:
    """FR-ACC-2: editing onboarding fields must not touch admin flag, consent or access window."""
    granted = apply_consent(_onboard(), corpus_consent=True, now=NOW)
    admin = granted.model_copy(update={"is_admin": True, "access_until": NOW + timedelta(days=3)})
    updated = apply_onboarding(
        admin,
        user_id=admin.user_id,
        full_name="Asha R.",
        branch=Branch.ECE,
        college=None,
        graduation_year=None,
        target_companies=[],
        placed_company="acme",
        adult_confirmed=True,
        now=NOW + timedelta(days=1),
    )
    assert updated.full_name == "Asha R."
    assert updated.branch is Branch.ECE
    assert updated.is_admin is True
    assert updated.corpus_consent is True
    assert updated.corpus_consent_at == NOW
    assert updated.access_until == NOW + timedelta(days=3)


def test_fr_acc_3_grant_sets_consent_timestamp() -> None:
    """FR-ACC-3: granting consent records when it was given."""
    granted = apply_consent(_onboard(), corpus_consent=True, now=NOW)
    assert granted.corpus_consent is True
    assert granted.corpus_consent_at == NOW


def test_fr_acc_3_repeated_grant_keeps_original_timestamp() -> None:
    """FR-ACC-3: re-granting does not move the consent timestamp."""
    first = apply_consent(_onboard(), corpus_consent=True, now=NOW)
    again = apply_consent(first, corpus_consent=True, now=NOW + timedelta(days=5))
    assert again.corpus_consent_at == NOW


def test_fr_acc_3_revoke_clears_consent_and_timestamp() -> None:
    """FR-ACC-3: consent is revocable; revoking clears both the flag and the timestamp."""
    granted = apply_consent(_onboard(), corpus_consent=True, now=NOW)
    revoked = apply_consent(granted, corpus_consent=False, now=NOW + timedelta(days=1))
    assert revoked.corpus_consent is False
    assert revoked.corpus_consent_at is None


def test_default_consent_is_off() -> None:
    """FR-ACC-3: consent defaults to off, so sessions are never used without an explicit grant."""
    assert _onboard().corpus_consent is False


@pytest.mark.parametrize(
    ("access_until", "expected"),
    [
        (None, True),  # OQ-1: NULL = default access
        (NOW + timedelta(seconds=1), True),
        (NOW, False),  # boundary: expires at the instant given
        (NOW - timedelta(days=1), False),  # past date = access_expired
    ],
)
def test_fr_acc_5_access_window(access_until: datetime | None, expected: bool) -> None:
    """Access window per OQ-1."""
    assert has_access(access_until, NOW) is expected
