"""identity application errors (mapped to problem+json by the shared handlers)."""

from __future__ import annotations

from mockos.shared.errors import ConflictError


class GiftCodeRedeemedError(ConflictError):
    code = "gift_code_redeemed"
    title = "Gift code already redeemed"


class GiftCodeExpiredError(ConflictError):
    code = "gift_code_expired"
    title = "Gift code expired"
