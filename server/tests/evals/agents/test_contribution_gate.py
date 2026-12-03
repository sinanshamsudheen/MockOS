"""Contribution gate precision (docs/TESTING.md §2, FR-CORP-4).

Precision on accepted contributions >= 0.9 against labelled samples. Acceptance mirrors
Settings.CONTRIBUTION_ACCEPT_MIN (default 0.6); the eval asserts the gate's own scores.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic_evals import Case, Dataset

from mockos.modules.agents.application.public import ContributionAssessmentResult

pytestmark = [pytest.mark.evals, pytest.mark.needs_keys]

PRECISION_MIN = 0.9
ACCEPT_MIN = 0.6


@dataclass(frozen=True)
class Labelled:
    text: str
    good: bool


SAMPLES: tuple[Labelled, ...] = (
    Labelled(
        "Company: Acme. Round: DSA. Q1: Given a list of intervals, merge overlapping ones. "
        "Q2: Find the k-th largest element in a stream.",
        good=True,
    ),
    Labelled("Had a good interview, they asked about arrays. Good luck to all.", good=False),
)


@pytest.mark.evals
@pytest.mark.needs_keys
async def test_contribution_gate_precision(agents_service) -> None:
    """FR-CORP-4: accepted contributions are precise (>= 0.9 on the labelled set)."""

    async def task(sample: Labelled) -> ContributionAssessmentResult:
        return await agents_service.assess_contribution(sample.text, None, None)

    dataset: Dataset[Labelled, ContributionAssessmentResult, None] = Dataset(
        name="contribution_gate",
        cases=[Case(name=f"sample_{i}", inputs=s) for i, s in enumerate(SAMPLES)],
    )
    report = await dataset.evaluate(task, name="contribution_gate")
    outcomes = [
        (case.output, case.inputs.good)
        for case in report.cases
        if min(case.output.completeness, case.output.specificity) >= ACCEPT_MIN
    ]
    assert outcomes, "gate accepted nothing; the labelled set has good samples"
    precision = sum(1 for _, good in outcomes if good) / len(outcomes)
    assert precision >= PRECISION_MIN
