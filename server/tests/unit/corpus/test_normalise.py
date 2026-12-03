"""Normalisation of company slugs, round types, branches and difficulty (RAG.md §3)."""

import pytest

from mockos.modules.corpus.domain.normalise import branch, company_slug, difficulty, round_type
from mockos.shared.types import Branch, Difficulty


def test_company_slug_lowercases_and_hyphenates() -> None:
    assert company_slug("Amazon India") == "amazon-india"


def test_company_slug_strips_punctuation_and_accents() -> None:
    assert company_slug("  TCS  NQT!! ") == "tcs-nqt"
    assert company_slug("Café Labs") == "cafe-labs"


def test_company_slug_rejects_empty_result() -> None:
    with pytest.raises(ValueError):
        company_slug("  !!! ")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("System Design", "system_design"),
        ("system-design", "system_design"),
        ("HR Round", "hr"),
        ("Coding round", "coding"),
        ("DSA", "dsa"),
        ("aptitude", "aptitude"),
    ],
)
def test_round_type_canonical_values(raw: str, expected: str) -> None:
    assert round_type(raw) == expected


def test_round_type_rejects_empty() -> None:
    with pytest.raises(ValueError):
        round_type("  ")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("CSE", Branch.CS), ("Computer Science", Branch.CS), ("ece", Branch.ECE),
     ("Mechanical", Branch.MECH), ("other", Branch.OTHER)],
)  # fmt: skip
def test_branch_aliases(raw: str, expected: Branch) -> None:
    assert branch(raw) == expected


def test_branch_unknown_raises() -> None:
    with pytest.raises(ValueError):
        branch("astrology")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("Easy", Difficulty.EASY), ("med", Difficulty.MEDIUM), ("Moderate", Difficulty.MEDIUM),
     ("tough", Difficulty.HARD), ("hard", Difficulty.HARD)],
)  # fmt: skip
def test_difficulty_aliases(raw: str, expected: Difficulty) -> None:
    assert difficulty(raw) == expected


def test_difficulty_unknown_raises() -> None:
    with pytest.raises(ValueError):
        difficulty("impossible")
