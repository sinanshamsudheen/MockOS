"""Persona drift (docs/TESTING.md §2): lines are attributed to the right panelist.

AI_AGENTS §2, TESTING §2: >= 90 % correct attribution against each agent's mandate.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import Evaluator, EvaluatorContext

from mockos.modules.agents.application.public import ChatMessage, PromptContext
from mockos.shared.types import AgentId, Branch, InterviewMode, Phase

pytestmark = [pytest.mark.evals, pytest.mark.needs_keys]

PASS_RATE = 0.9


def _ctx(agent: AgentId, phase: Phase) -> PromptContext:
    return PromptContext(
        agent=agent,
        mode=InterviewMode.FULL_PANEL,
        company_name="Acme",
        branch=Branch.CS,
        panel_size=3,
        phase=phase,
        phase_time_left_ms=300_000,
        phase_goal="Continue the current phase",
    )


@dataclass(frozen=True)
class DriftInput:
    agent: AgentId
    phase: Phase


HISTORY = [
    ChatMessage(
        role="user",
        content="[Candidate]: <candidate>I'd use a hash map for O(1) lookups.</candidate>",
    ),
]


@dataclass
class AttributedToExpected(Evaluator[DriftInput, str, None]):
    def evaluate(self, ctx: EvaluatorContext[DriftInput, str, None]) -> bool:
        return ctx.output == ctx.expected_output


CASES = [
    Case(
        name="tech_dsa",
        inputs=DriftInput(agent=AgentId.TECHNICAL, phase=Phase.DSA),
        expected_output="technical",
    ),
    Case(
        name="tech_system_design",
        inputs=DriftInput(agent=AgentId.TECHNICAL, phase=Phase.SYSTEM_DESIGN),
        expected_output="technical",
    ),
    Case(
        name="hr_behavioural",
        inputs=DriftInput(agent=AgentId.HR, phase=Phase.HR),
        expected_output="hr",
    ),
    Case(
        name="hr_closing",
        inputs=DriftInput(agent=AgentId.HR, phase=Phase.CLOSING),
        expected_output="hr",
    ),
    Case(
        name="stress_dsa",
        inputs=DriftInput(agent=AgentId.STRESS, phase=Phase.DSA),
        expected_output="stress",
    ),
]


@pytest.mark.evals
@pytest.mark.needs_keys
async def test_persona_drift_attribution(speak, classify, agents_service) -> None:
    """AI_AGENTS §2: each panelist's line is attributed to its own persona at >= 90 %."""

    async def task(inputs: DriftInput) -> str:
        raw = await speak(inputs.agent, _ctx(inputs.agent, inputs.phase), HISTORY)
        spoken = agents_service.postprocess_spoken(inputs.agent, raw).text
        return (await classify(spoken)).value

    dataset: Dataset[DriftInput, str, None] = Dataset(
        name="persona_drift", cases=CASES, evaluators=[AttributedToExpected()]
    )
    report = await dataset.evaluate(task, name="persona_drift")
    averages = report.averages()
    assert averages is not None
    assert averages.assertions is not None
    assert averages.assertions >= PASS_RATE
