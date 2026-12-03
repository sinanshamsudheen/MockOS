"""Gift codes: generation, validity and access extension (pure; no I/O)."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import UserId

GIFT_CODE_LENGTH = 10
# Unambiguous Crockford-style alphabet: no 0/O, no 1/I.
GIFT_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class GiftCodeStatus(StrEnum):
    VALID = "valid"
    REDEEMED = "redeemed"
    EXPIRED = "expired"


class GiftCode(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    issuer_id: UserId
    contribution_id: UUID | None
    days: int
    redeemed_by: UserId | None
    redeemed_at: datetime | None
    expires_at: datetime


def new_gift_code() -> str:
    return "".join(secrets.choice(GIFT_CODE_ALPHABET) for _ in range(GIFT_CODE_LENGTH))


def normalize_gift_code(raw: str) -> str:
    return raw.strip().upper()


def gift_code_expiry(now: datetime, valid_days: int) -> datetime:
    return now + timedelta(days=valid_days)


def gift_code_status(code: GiftCode, now: datetime) -> GiftCodeStatus:
    if code.redeemed_at is not None:
        return GiftCodeStatus.REDEEMED
    if now >= code.expires_at:
        return GiftCodeStatus.EXPIRED
    return GiftCodeStatus.VALID


def extend_access(access_until: datetime | None, now: datetime, days: int) -> datetime:
    """Extend from ``max(now, access_until)`` so redeeming early never loses time."""
    start = access_until if access_until is not None and access_until > now else now
    return start + timedelta(days=days)
