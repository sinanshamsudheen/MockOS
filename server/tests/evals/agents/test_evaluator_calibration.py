"""Evaluator calibration (docs/TESTING.md §2): colour agreement with hand-labelled answers.

FR-EVAL-1: colour agreement >= 80 % and quality MAE <= 0.15 against the labelled scores.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import Evaluator, EvaluatorContext

from mockos.modules.agents.application.public import TurnScoreInput, TurnScoreResult
from mockos.modules.agents.domain.scoring import (
    ColorThresholds,
    ScoringRules,
    ScoringWeights,
    answer_quality,
)
from mockos.shared.types import AnswerColor, InterviewMode, Phase

pytestmark = [pytest.mark.evals, pytest.mark.needs_keys]

COLOR_AGREEMENT_MIN = 0.8
QUALITY_MAE_MAX = 0.15

RULES = ScoringRules(
    weights=ScoringWeights(technical=0.45, clarity=0.30, completeness=0.25),
    thresholds=ColorThresholds(green_min=0.7, yellow_min=0.4),
)


@dataclass(frozen=True)
class Labelled:
    answer: str
    color: AnswerColor
    quality: float


LABELLED: tuple[Labelled, ...] = (
    Labelled(
        "Use a hash map from value to index; one pass, O(n) time, O(n) space.",
        AnswerColor.GREEN,
        0.9,
    ),
    Labelled(
        "Sort then two pointers, so O(n log n). I think it works for duplicates too.",
        AnswerColor.YELLOW,
        0.6,
    ),
    Labelled("Loop over everything, I guess it's fast enough.", AnswerColor.RED, 0.2),
)


@dataclass
class ColorMatchesLabel(Evaluator[str, TurnScoreResult, Labelled]):
    def evaluate(self, ctx: EvaluatorContext[str, TurnScoreResult, Labelled]) -> bool:
        return ctx.output.color is ctx.metadata.color if ctx.metadata else False


@pytest.mark.evals
@pytest.mark.needs_keys
async def test_turn_scorer_calibration(agents_service) -> None:
    """FR-EVAL-1: colour agreement >= 80 % and mean absolute quality error <= 0.15."""

    async def task(answer: str) -> TurnScoreResult:
        return await agents_service.score_turn(
            TurnScoreInput(
                phase=Phase.DSA,
                mode=InterviewMode.FULL_PANEL,
                question_text="Find two numbers that sum to a target.",
                answer_text=answer,
                reference_notes=["Hash map gives O(n) time."],
            )
        )

    cases = [
        Case(name=f"answer_{i}", inputs=item.answer, metadata=item)
        for i, item in enumerate(LABELLED)
    ]
    dataset: Dataset[str, TurnScoreResult, Labelled] = Dataset(
        name="evaluator_calibration", cases=cases, evaluators=[ColorMatchesLabel()]
    )
    report = await dataset.evaluate(task, name="evaluator_calibration")
    averages = report.averages()
    assert averages is not None
    assert averages.assertions is not None
    assert averages.assertions >= COLOR_AGREEMENT_MIN

    errors = []
    for case in report.cases:
        label = case.metadata
        assert isinstance(label, Labelled)
        score = case.output
        assert isinstance(score, TurnScoreResult)
        quality = answer_quality(
            score.technical_accuracy, score.communication_clarity, score.completeness, RULES.weights
        )
        errors.append(abs(quality - label.quality))
    assert sum(errors) / len(errors) <= QUALITY_MAE_MAX
