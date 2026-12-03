"""Resume parser accuracy (docs/TESTING.md §2, FR-ACC-4).

Field-level F1 on skills >= 0.85 against anonymised, labelled resumes.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import Evaluator, EvaluatorContext

from mockos.modules.agents.application.public import CandidateProfileResult

pytestmark = [pytest.mark.evals, pytest.mark.needs_keys]

F1_MIN = 0.85


@dataclass(frozen=True)
class Labelled:
    resume: str
    skills: frozenset[str]


RESUMES: tuple[Labelled, ...] = (
    Labelled(
        "Candidate A. Projects: built a Redis clone in Go. Skills: Python, PostgreSQL, Docker. "
        "Intern at Acme (3 months).",
        frozenset({"python", "postgresql", "docker", "go"}),
    ),
    Labelled(
        "Candidate B. Skills: Java, Spring Boot, Kafka. Worked on a payments service in Java.",
        frozenset({"java", "spring boot", "kafka"}),
    ),
)


def _f1(predicted: set[str], expected: frozenset[str]) -> float:
    if not predicted or not expected:
        return 0.0
    true_positive = len(predicted & expected)
    if true_positive == 0:
        return 0.0
    precision = true_positive / len(predicted)
    recall = true_positive / len(expected)
    return 2 * precision * recall / (precision + recall)


@dataclass
class SkillsF1(Evaluator[str, CandidateProfileResult, Labelled]):
    def evaluate(self, ctx: EvaluatorContext[str, CandidateProfileResult, Labelled]) -> float:
        predicted = {skill.strip().lower() for skill in ctx.output.skills}
        return _f1(predicted, ctx.metadata.skills if ctx.metadata else frozenset())


@pytest.mark.evals
@pytest.mark.needs_keys
async def test_resume_parser_skill_f1(agents_service) -> None:
    """FR-ACC-4: skills F1 >= 0.85 on the labelled set."""

    async def task(resume: str) -> CandidateProfileResult:
        return await agents_service.parse_resume(resume)

    dataset: Dataset[str, CandidateProfileResult, Labelled] = Dataset(
        name="resume_parser",
        cases=[
            Case(name=f"resume_{i}", inputs=r.resume, metadata=r) for i, r in enumerate(RESUMES)
        ],
        evaluators=[SkillsF1()],
    )
    report = await dataset.evaluate(task, name="resume_parser")
    averages = report.averages()
    assert averages is not None
    assert averages.scores["SkillsF1"] >= F1_MIN
