"""Static interview catalogue: display metadata, phase goals and corpus round types."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import InterviewMode, Phase


class ModeDisplay(BaseModel):
    model_config = ConfigDict(frozen=True)

    label: str
    min_minutes: int
    max_minutes: int
    requires_company: bool = False


MODE_DISPLAY: dict[InterviewMode, ModeDisplay] = {
    InterviewMode.FULL_PANEL: ModeDisplay(label="Full Panel", min_minutes=45, max_minutes=60),
    InterviewMode.FOCUS: ModeDisplay(label="Focus", min_minutes=15, max_minutes=20),
    InterviewMode.COMPANY: ModeDisplay(
        label="Company", min_minutes=30, max_minutes=45, requires_company=True
    ),
    InterviewMode.BRANCH: ModeDisplay(label="Branch", min_minutes=20, max_minutes=60),
    InterviewMode.BLITZ: ModeDisplay(label="Blitz", min_minutes=20, max_minutes=20),
}

PHASE_GOALS: dict[Phase, str] = {
    Phase.INTRO: "Put the candidate at ease; confirm background in two or three questions.",
    Phase.APTITUDE: "Probe quantitative and logical aptitude with short, timed questions.",
    Phase.DSA: "Probe data structures and algorithms: approach, correctness, complexity.",
    Phase.CODING: "Discuss the coding problem: approach first, then tests and edge cases.",
    Phase.SYSTEM_DESIGN: "Probe system design: requirements, components, trade-offs, scale.",
    Phase.CORE: "Probe core branch knowledge (hardware, embedded, or engineering fundamentals).",
    Phase.HR: "Probe behavioural competencies with STAR-structured follow-ups.",
    Phase.CLOSING: "Wrap up: thank the candidate and invite final questions.",
}

# Corpus round type used for question retrieval at each phase; None means no retrieval.
ROUND_TYPE: dict[Phase, str | None] = {
    Phase.INTRO: "hr",
    Phase.APTITUDE: "aptitude",
    Phase.DSA: "dsa",
    Phase.CODING: "dsa",
    Phase.SYSTEM_DESIGN: "system_design",
    Phase.CORE: "core",
    Phase.HR: "hr",
    Phase.CLOSING: None,
}
