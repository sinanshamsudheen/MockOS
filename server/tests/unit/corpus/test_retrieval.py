"""RAG.md §4: fallback widening and difficulty ranges for question retrieval."""

import pytest

from mockos.modules.corpus.domain.retrieval import Scope, difficulty_range, widening_level
from mockos.shared.types import Difficulty


def test_company_scope_when_company_has_enough_questions() -> None:
    assert widening_level(company_count=20, track_count=500, minimum=20) is Scope.COMPANY


def test_widens_to_track_when_company_is_short() -> None:
    assert widening_level(company_count=19, track_count=25, minimum=20) is Scope.TRACK


def test_widens_to_generic_when_track_is_also_short() -> None:
    assert widening_level(company_count=0, track_count=3, minimum=20) is Scope.GENERIC


def test_difficulty_range_is_inclusive_and_ordered() -> None:
    assert difficulty_range(Difficulty.EASY, Difficulty.MEDIUM) == (
        Difficulty.EASY,
        Difficulty.MEDIUM,
    )
    assert difficulty_range(Difficulty.HARD, Difficulty.HARD) == (Difficulty.HARD,)


def test_difficulty_range_rejects_inverted_bounds() -> None:
    with pytest.raises(ValueError):
        difficulty_range(Difficulty.HARD, Difficulty.EASY)
