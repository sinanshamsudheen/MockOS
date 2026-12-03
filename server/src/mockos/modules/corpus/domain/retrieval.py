"""RAG.md §4: fallback widening (company -> track -> generic) and difficulty ranges."""

from __future__ import annotations

from enum import StrEnum

from mockos.shared.types import Difficulty

_ORDER = (Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD)


class Scope(StrEnum):
    COMPANY = "company"
    TRACK = "track"
    GENERIC = "generic"


def widening_level(company_count: int, track_count: int, minimum: int) -> Scope:
    """Stay on the company while it has enough questions for the round, else widen."""
    if company_count >= minimum:
        return Scope.COMPANY
    if track_count >= minimum:
        return Scope.TRACK
    return Scope.GENERIC


def difficulty_range(low: Difficulty, high: Difficulty) -> tuple[Difficulty, ...]:
    lo, hi = _ORDER.index(low), _ORDER.index(high)
    if lo > hi:
        raise ValueError("difficulty_min must not exceed difficulty_max")
    return _ORDER[lo : hi + 1]
