"""Phase plans per interview mode (PRD §5.2, AI_AGENTS.md §4). Pure data + construction."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.interview.domain.models import ModePlan, PhaseSlot
from mockos.shared.types import AgentId, Branch, FocusTopic, InterviewMode, Phase

MINUTE_MS = 60_000
BLITZ_STRESS_FROM_MS = 0  # Blitz: Stress Tester active from session start ("minute 1")

DEFAULT_OWNER: dict[Phase, AgentId] = {
    Phase.INTRO: AgentId.HR,
    Phase.DSA: AgentId.TECHNICAL,
    Phase.CODING: AgentId.TECHNICAL,
    Phase.SYSTEM_DESIGN: AgentId.TECHNICAL,
    Phase.CORE: AgentId.TECHNICAL,
    Phase.APTITUDE: AgentId.TECHNICAL,
    Phase.HR: AgentId.HR,
    Phase.CLOSING: AgentId.HR,
}


class InvalidModeError(ValueError):
    """The requested mode/branch/topic combination has no plan."""


class PhaseSpec(BaseModel):
    """A company-profile phase (owner given explicitly)."""

    model_config = ConfigDict(frozen=True)

    phase: Phase
    owner: AgentId
    minutes: int = Field(gt=0)


def _spec(phase: Phase, minutes: int) -> PhaseSpec:
    return PhaseSpec(phase=phase, owner=DEFAULT_OWNER[phase], minutes=minutes)


DEFAULT_COMPANY_PHASES: tuple[PhaseSpec, ...] = (
    _spec(Phase.INTRO, 3),
    _spec(Phase.DSA, 20),
    _spec(Phase.HR, 10),
    _spec(Phase.CLOSING, 2),
)


def _to_plan(
    mode: InterviewMode,
    specs: Sequence[PhaseSpec],
    *,
    agents: frozenset[AgentId],
    stress_allowed: bool,
    stress_from_ms: int = 0,
) -> ModePlan:
    slots = tuple(
        PhaseSlot(phase=s.phase, owner=s.owner, duration_ms=s.minutes * MINUTE_MS) for s in specs
    )
    return ModePlan(
        mode=mode,
        slots=slots,
        agents=agents,
        stress_allowed=stress_allowed,
        stress_from_ms=stress_from_ms,
    )


def _full_panel(branch: Branch) -> ModePlan:
    specs = [
        _spec(Phase.INTRO, 2),
        _spec(Phase.DSA, 10),
        _spec(Phase.CODING, 15),
        _spec(Phase.SYSTEM_DESIGN, 10),
        _spec(Phase.HR, 10),
        _spec(Phase.CLOSING, 2),
    ]
    if branch != Branch.CS:
        specs = [s for s in specs if s.phase != Phase.SYSTEM_DESIGN]
    return _to_plan(
        InterviewMode.FULL_PANEL,
        specs,
        agents=frozenset({AgentId.TECHNICAL, AgentId.HR, AgentId.STRESS}),
        stress_allowed=True,
    )


def _focus(topic: FocusTopic | None) -> ModePlan:
    if topic is None:
        raise InvalidModeError("focus mode requires a focus_topic")
    phase, owner = {
        FocusTopic.DSA: (Phase.DSA, AgentId.TECHNICAL),
        FocusTopic.SYSTEM_DESIGN: (Phase.SYSTEM_DESIGN, AgentId.TECHNICAL),
        FocusTopic.HR: (Phase.HR, AgentId.HR),
    }[topic]
    return _to_plan(
        InterviewMode.FOCUS,
        [PhaseSpec(phase=phase, owner=owner, minutes=15)],
        agents=frozenset({owner}),
        stress_allowed=False,
    )


def _company(company_phases: Sequence[PhaseSpec] | None) -> ModePlan:
    specs = list(company_phases) if company_phases else list(DEFAULT_COMPANY_PHASES)
    return _to_plan(
        InterviewMode.COMPANY,
        specs,
        agents=frozenset(s.owner for s in specs),
        stress_allowed=False,
    )


def _branch(branch: Branch) -> ModePlan:
    if branch == Branch.CS:
        specs = [
            _spec(Phase.INTRO, 2),
            _spec(Phase.DSA, 20),
            _spec(Phase.CODING, 15),
            _spec(Phase.CLOSING, 2),
        ]
    elif branch == Branch.ECE:
        specs = [
            _spec(Phase.INTRO, 2),
            _spec(Phase.CORE, 15),
            _spec(Phase.DSA, 15),
            _spec(Phase.CLOSING, 2),
        ]
    else:  # MECH and OTHER: core engineering aptitude + IT
        specs = [
            _spec(Phase.INTRO, 2),
            _spec(Phase.APTITUDE, 10),
            _spec(Phase.CORE, 15),
            _spec(Phase.CLOSING, 2),
        ]
    return _to_plan(
        InterviewMode.BRANCH,
        specs,
        agents=frozenset(s.owner for s in specs),
        stress_allowed=False,
    )


def _blitz() -> ModePlan:
    return _to_plan(
        InterviewMode.BLITZ,
        [_spec(Phase.DSA, 20)],
        agents=frozenset({AgentId.TECHNICAL, AgentId.STRESS}),
        stress_allowed=True,
        stress_from_ms=BLITZ_STRESS_FROM_MS,
    )


def build_plan(
    mode: InterviewMode,
    *,
    branch: Branch,
    focus_topic: FocusTopic | None = None,
    company_phases: Sequence[PhaseSpec] | None = None,
) -> ModePlan:
    """Plan for a session. ``company_phases`` is the company profile's phase plan (Company mode)."""
    if mode == InterviewMode.FULL_PANEL:
        return _full_panel(branch)
    if mode == InterviewMode.FOCUS:
        return _focus(focus_topic)
    if mode == InterviewMode.COMPANY:
        return _company(company_phases)
    if mode == InterviewMode.BRANCH:
        return _branch(branch)
    if mode == InterviewMode.BLITZ:
        return _blitz()
    raise InvalidModeError(f"unknown mode {mode}")  # pragma: no cover - enum is exhaustive
