"""FR-CORP-4: contribution quality gate thresholds (RAG.md §3)."""

import pytest
from pydantic import ValidationError

from mockos.modules.corpus.domain.gate import GateThresholds, decide
from mockos.shared.types import ContributionStatus

T = GateThresholds(accept_min=0.6, reject_below=0.4)


@pytest.mark.parametrize(
    ("completeness", "specificity", "expected"),
    [
        (0.6, 0.6, ContributionStatus.ACCEPTED),  # both exactly at accept_min
        (0.95, 0.8, ContributionStatus.ACCEPTED),
        (0.39, 0.9, ContributionStatus.REJECTED),  # any score below reject_below
        (0.9, 0.39, ContributionStatus.REJECTED),
        (0.0, 0.0, ContributionStatus.REJECTED),
        (0.4, 0.4, ContributionStatus.NEEDS_REVIEW),  # reject_below is exclusive
        (0.4, 0.9, ContributionStatus.NEEDS_REVIEW),
        (0.59, 0.95, ContributionStatus.NEEDS_REVIEW),  # one score below accept_min
        (0.59, 0.59, ContributionStatus.NEEDS_REVIEW),
    ],
)
def test_decide_thresholds(
    completeness: float, specificity: float, expected: ContributionStatus
) -> None:
    assert decide(completeness, specificity, T) is expected


def test_accept_takes_precedence_over_reject_band() -> None:
    lenient = GateThresholds(accept_min=0.3, reject_below=0.3)
    assert decide(0.3, 0.3, lenient) is ContributionStatus.ACCEPTED


def test_thresholds_must_not_invert() -> None:
    with pytest.raises(ValidationError):
        GateThresholds(accept_min=0.4, reject_below=0.6)


def test_thresholds_are_probabilities() -> None:
    with pytest.raises(ValidationError):
        GateThresholds(accept_min=1.5, reject_below=0.4)
