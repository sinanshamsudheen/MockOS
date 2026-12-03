"""Deterministic contact-detail pre-pass for the PII scrubber (FR-CORP-2).

Runs before the LLM so raw emails and phone numbers never reach a prompt, and again on the
LLM output as a validator so a model cannot reintroduce them.
"""

from __future__ import annotations

import re
from typing import Final

EMAIL_REDACTION: Final = "[EMAIL]"
PHONE_REDACTION: Final = "[PHONE]"

_EMAIL_RE: Final = re.compile(
    r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)
_PHONE_CANDIDATE_RE: Final = re.compile(r"(?<!\w)[(+]?\d[\d\s().-]{7,}\d(?!\w)")
_MIN_PHONE_DIGITS: Final = 10
_MAX_PHONE_DIGITS: Final = 15


def _is_phone(candidate: str) -> bool:
    digits = sum(ch.isdigit() for ch in candidate)
    return _MIN_PHONE_DIGITS <= digits <= _MAX_PHONE_DIGITS


def find_contact_details(text: str) -> set[str]:
    """Return the entity types ('email', 'phone') present in ``text``."""
    found: set[str] = set()
    if _EMAIL_RE.search(text):
        found.add("email")
    if any(_is_phone(m.group(0)) for m in _PHONE_CANDIDATE_RE.finditer(text)):
        found.add("phone")
    return found


def redact_contact_details(text: str) -> tuple[str, set[str]]:
    """Replace emails and phone numbers with tokens; return the redacted text and types removed."""
    removed: set[str] = set()

    def _email(_: re.Match[str]) -> str:
        removed.add("email")
        return EMAIL_REDACTION

    def _phone(match: re.Match[str]) -> str:
        if not _is_phone(match.group(0)):
            return match.group(0)
        removed.add("phone")
        return PHONE_REDACTION

    text = _EMAIL_RE.sub(_email, text)
    text = _PHONE_CANDIDATE_RE.sub(_phone, text)
    return text, removed
