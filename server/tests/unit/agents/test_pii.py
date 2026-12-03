"""Deterministic contact-detail pre-pass (FR-CORP-2)."""

from __future__ import annotations

import pytest

from mockos.modules.agents.domain.pii import (
    EMAIL_REDACTION,
    PHONE_REDACTION,
    find_contact_details,
    redact_contact_details,
)


def test_email_is_redacted() -> None:
    """FR-CORP-2: emails are removed before any LLM sees them."""
    text, removed = redact_contact_details("Reach me at jane.doe+jobs@example.co.in please")
    assert text == f"Reach me at {EMAIL_REDACTION} please"
    assert removed == {"email"}


@pytest.mark.parametrize(
    "phone",
    ["+91 98765 43210", "(415) 555-2671", "415.555.2671", "+1-415-555-2671"],
)
def test_phone_numbers_are_redacted(phone: str) -> None:
    text, removed = redact_contact_details(f"call {phone} tonight")
    assert text == f"call {PHONE_REDACTION} tonight"
    assert removed == {"phone"}


@pytest.mark.parametrize(
    "harmless", ["built in 2024-2025", "v1.2.3 released", "port 8080", "n=1000000"]
)
def test_numbers_that_are_not_phones_are_kept(harmless: str) -> None:
    text, removed = redact_contact_details(harmless)
    assert text == harmless
    assert removed == set()


def test_find_contact_details_reports_types() -> None:
    assert find_contact_details("mail a@b.io or 415 555 2671") == {"email", "phone"}
    assert find_contact_details("nothing here") == set()


def test_redaction_is_idempotent() -> None:
    once, _ = redact_contact_details("a@b.io 415-555-2671")
    twice, removed = redact_contact_details(once)
    assert twice == once
    assert removed == set()
    assert find_contact_details(once) == set()
