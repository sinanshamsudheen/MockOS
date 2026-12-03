"""Ports the agents application layer depends on.

``StructuredLlm`` is the only place structured (PydanticAI) calls leave the module. Each method
takes the already-rendered, already-wrapped user prompt and returns a validated DTO.
Implemented by ``providers/pydantic_ai_agents.py``; faked in unit tests.
"""

from __future__ import annotations

from typing import Protocol

from mockos.modules.agents.application.public import (
    CandidateProfileResult,
    ContributionAssessmentResult,
    ReportNarrativeResult,
    ScrubbedText,
    ThoughtExplanation,
    TurnScoreResult,
)


class StructuredLlm(Protocol):
    async def score_turn(self, prompt: str) -> TurnScoreResult: ...

    async def explain_thought(self, prompt: str) -> ThoughtExplanation: ...

    async def write_report(self, prompt: str) -> ReportNarrativeResult: ...

    async def parse_resume(self, prompt: str) -> CandidateProfileResult: ...

    async def assess_contribution(self, prompt: str) -> ContributionAssessmentResult: ...

    async def scrub_pii(self, prompt: str) -> ScrubbedText: ...
