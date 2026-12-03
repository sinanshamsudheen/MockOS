"""Gift code generation, validity and redemption arithmetic (FR-CORP-4, FR-ACC-5 access window)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from mockos.modules.identity.domain.gift import (
    GIFT_CODE_ALPHABET,
    GIFT_CODE_LENGTH,
    GiftCode,
    GiftCodeStatus,
    extend_access,
    gift_code_expiry,
    gift_code_status,
    new_gift_code,
    normalize_gift_code,
)
from mockos.shared.types import UserId, new_id

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


def _code(**overrides: object) -> GiftCode:
    base: dict[str, object] = {
        "code": "ABCDEFGHJK",
        "issuer_id": UserId(new_id()),
        "contribution_id": None,
        "days": 14,
        "redeemed_by": None,
        "redeemed_at": None,
        "expires_at": NOW + timedelta(days=90),
    }
    base.update(overrides)
    return GiftCode.model_validate(base)


def test_fr_corp_4_gift_code_is_ten_chars_from_unambiguous_alphabet() -> None:
    """FR-CORP-4: 10-char code, no look-alike characters (0, O, 1, I)."""
    for _ in range(200):
        code = new_gift_code()
        assert len(code) == GIFT_CODE_LENGTH == 10
        assert set(code) <= set(GIFT_CODE_ALPHABET)
    assert not set("01OI") & set(GIFT_CODE_ALPHABET)


def test_fr_corp_4_gift_codes_are_unique_in_practice() -> None:
    """FR-CORP-4: codes come from a CSPRNG, so a sample of draws has no collisions."""
    codes = {new_gift_code() for _ in range(5000)}
    assert len(codes) == 5000


def test_normalize_strips_and_uppercases() -> None:
    assert normalize_gift_code("  abcd234567 ") == "ABCD234567"


def test_expiry_is_now_plus_valid_days() -> None:
    assert gift_code_expiry(NOW, 90) == NOW + timedelta(days=90)


def test_unredeemed_unexpired_code_is_valid() -> None:
    assert gift_code_status(_code(), NOW) is GiftCodeStatus.VALID


def test_redeemed_code_is_redeemed_even_if_not_expired() -> None:
    code = _code(redeemed_at=NOW, redeemed_by=UserId(new_id()))
    assert gift_code_status(code, NOW) is GiftCodeStatus.REDEEMED


def test_code_expires_at_the_boundary_instant() -> None:
    code = _code(expires_at=NOW)
    assert gift_code_status(code, NOW) is GiftCodeStatus.EXPIRED


def test_redeemed_takes_precedence_over_expired() -> None:
    code = _code(expires_at=NOW - timedelta(days=1), redeemed_at=NOW - timedelta(days=2))
    assert gift_code_status(code, NOW) is GiftCodeStatus.REDEEMED


def test_fr_acc_5_extend_from_now_when_no_access_window() -> None:
    """OQ-1: NULL access_until counts from now."""
    assert extend_access(None, NOW, 14) == NOW + timedelta(days=14)


def test_extend_from_existing_future_access() -> None:
    """Redeeming early adds to the remaining window rather than replacing it."""
    current = NOW + timedelta(days=3)
    assert extend_access(current, NOW, 14) == current + timedelta(days=14)


def test_extend_from_now_when_access_has_lapsed() -> None:
    """A lapsed window restarts from now, never from the past."""
    assert extend_access(NOW - timedelta(days=30), NOW, 14) == NOW + timedelta(days=14)
