"""Normalisation of company slugs, round types, branches and difficulty (RAG.md §3)."""

from __future__ import annotations

import re
import unicodedata

from mockos.shared.types import Branch, Difficulty

_NON_SLUG = re.compile(r"[^a-z0-9]+")
_NON_ROUND = re.compile(r"[^a-z0-9_]")
_SEPARATORS = re.compile(r"[\s\-]+")

_ROUND_ALIASES = {
    "system_design": "system_design",
    "sd": "system_design",
    "hr": "hr",
    "hr_round": "hr",
    "behavioural": "hr",
    "behavioral": "hr",
    "coding_round": "coding",
    "dsa_round": "dsa",
    "aptitude_test": "aptitude",
}

_BRANCH_ALIASES: dict[str, Branch] = {
    "cs": Branch.CS,
    "cse": Branch.CS,
    "computer_science": Branch.CS,
    "ece": Branch.ECE,
    "electronics": Branch.ECE,
    "mech": Branch.MECH,
    "mechanical": Branch.MECH,
    "other": Branch.OTHER,
}

_DIFFICULTY_ALIASES: dict[str, Difficulty] = {
    "easy": Difficulty.EASY,
    "medium": Difficulty.MEDIUM,
    "med": Difficulty.MEDIUM,
    "moderate": Difficulty.MEDIUM,
    "intermediate": Difficulty.MEDIUM,
    "hard": Difficulty.HARD,
    "difficult": Difficulty.HARD,
    "tough": Difficulty.HARD,
}


def company_slug(raw: str) -> str:
    """'Amazon India' -> 'amazon-india'. Accents are folded, punctuation becomes hyphens."""
    ascii_text = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
    slug = _NON_SLUG.sub("-", ascii_text.lower()).strip("-")
    if not slug:
        raise ValueError("company slug is empty")
    return slug


def round_type(raw: str) -> str:
    """'System Design' / 'system-design' -> 'system_design'; known aliases are mapped."""
    key = _SEPARATORS.sub("_", raw.strip().lower())
    key = _NON_ROUND.sub("", key)
    if not key:
        raise ValueError("round type is empty")
    return _ROUND_ALIASES.get(key, key)


def branch(raw: str) -> Branch:
    key = _SEPARATORS.sub("_", raw.strip().lower())
    try:
        return _BRANCH_ALIASES[key]
    except KeyError:
        raise ValueError(f"unknown branch: {raw!r}") from None


def difficulty(raw: str) -> Difficulty:
    try:
        return _DIFFICULTY_ALIASES[raw.strip().lower()]
    except KeyError:
        raise ValueError(f"unknown difficulty: {raw!r}") from None
