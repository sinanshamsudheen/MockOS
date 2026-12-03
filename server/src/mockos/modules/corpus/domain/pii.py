"""PII regex floor (RAG.md §3, SECURITY.md §7). Runs after the LLM scrubber, never instead of it.

Only structural identifiers are matched here: emails, phone numbers and URLs. Numbers that are
part of a problem statement (years, array sizes) are left alone.
"""

from __future__ import annotations

import re
from typing import Final

from pydantic import BaseModel, ConfigDict


class RegexScrubResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    removed: tuple[str, ...] = ()


_EMAIL: Final = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL: Final = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
# Indian mobile (optionally +91) or an international number written with a leading plus.
_PHONE: Final = re.compile(
    r"(?<![\w+])(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)"
    r"|\+\d{1,3}[\s-]?(?:\d[\s-]?){6,11}\d(?!\d)"
)

_RULES: Final[tuple[tuple[str, re.Pattern[str], str], ...]] = (
    ("email", _EMAIL, "[EMAIL]"),
    ("url", _URL, "[URL]"),
    ("phone", _PHONE, "[PHONE]"),
)


def regex_scrub(text: str) -> RegexScrubResult:
    removed: list[str] = []
    for kind, pattern, placeholder in _RULES:
        text, count = pattern.subn(placeholder, text)
        if count:
            removed.append(kind)
    return RegexScrubResult(text=text, removed=tuple(removed))
