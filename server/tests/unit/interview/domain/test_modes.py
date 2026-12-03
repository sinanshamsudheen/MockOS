"""FR-MODE-1..5: phase plans per mode, agent rosters and stress permission."""

import pytest

from mockos.modules.interview.domain.models import ModePlan
from mockos.modules.interview.domain.modes import (
    DEFAULT_COMPANY_PHASES,
    InvalidModeError,
    PhaseSpec,
    build_plan,
)
from mockos.shared.types import AgentId, Branch, FocusTopic, InterviewMode, Phase

MIN = 60_000


def _phases(plan: ModePlan) -> list[tuple[Phase, AgentId, int]]:
    return [(s.phase, s.owner, s.duration_ms // MIN) for s in plan.slots]


def test_full_panel_cs_matches_spec_order_and_durations() -> None:
    """FR-MODE-1: INTRO 2m HR, DSA 10m, CODING 15m, SYSTEM_DESIGN 10m, HR 10m, CLOSING 2m."""
    plan = build_plan(InterviewMode.FULL_PANEL, branch=Branch.CS)
    assert _phases(plan) == [
        (Phase.INTRO, AgentId.HR, 2),
        (Phase.DSA, AgentId.TECHNICAL, 10),
        (Phase.CODING, AgentId.TECHNICAL, 15),
        (Phase.SYSTEM_DESIGN, AgentId.TECHNICAL, 10),
        (Phase.HR, AgentId.HR, 10),
        (Phase.CLOSING, AgentId.HR, 2),
    ]
    assert plan.agents == {AgentId.TECHNICAL, AgentId.HR, AgentId.STRESS}
    assert plan.stress_allowed is True
    assert plan.time_limit_ms == 49 * MIN


@pytest.mark.parametrize("branch", [Branch.ECE, Branch.MECH, Branch.OTHER])
def test_full_panel_non_cs_drops_system_design(branch: Branch) -> None:
    """FR-MODE-1: system design is CS only."""
    plan = build_plan(InterviewMode.FULL_PANEL, branch=branch)
    assert Phase.SYSTEM_DESIGN not in [s.phase for s in plan.slots]
    assert [s.phase for s in plan.slots] == [
        Phase.INTRO,
        Phase.DSA,
        Phase.CODING,
        Phase.HR,
        Phase.CLOSING,
    ]


@pytest.mark.parametrize(
    ("topic", "phase", "owner"),
    [
        (FocusTopic.DSA, Phase.DSA, AgentId.TECHNICAL),
        (FocusTopic.SYSTEM_DESIGN, Phase.SYSTEM_DESIGN, AgentId.TECHNICAL),
        (FocusTopic.HR, Phase.HR, AgentId.HR),
    ],
)
def test_focus_is_single_agent_15_minutes(topic: FocusTopic, phase: Phase, owner: AgentId) -> None:
    """FR-MODE-2: one agent, 15-20 minutes, topic dsa/hr/system_design; no stress."""
    plan = build_plan(InterviewMode.FOCUS, branch=Branch.CS, focus_topic=topic)
    assert _phases(plan) == [(phase, owner, 15)]
    assert plan.agents == {owner}
    assert plan.stress_allowed is False


def test_focus_requires_topic() -> None:
    with pytest.raises(InvalidModeError):
        build_plan(InterviewMode.FOCUS, branch=Branch.CS)


def test_company_uses_default_phases_when_no_profile_plan() -> None:
    """FR-MODE-3: 30-45 minutes, default plan when the company has none."""
    plan = build_plan(InterviewMode.COMPANY, branch=Branch.CS)
    assert plan.time_limit_ms == 35 * MIN
    assert plan.agents == {AgentId.TECHNICAL, AgentId.HR}
    assert plan.stress_allowed is False
    assert len(plan.slots) == len(DEFAULT_COMPANY_PHASES)


def test_company_uses_profile_phase_plan_when_provided() -> None:
    """FR-MODE-3: the company profile's phase_plan wins over the default."""
    profile = [
        PhaseSpec(phase=Phase.INTRO, owner=AgentId.HR, minutes=5),
        PhaseSpec(phase=Phase.DSA, owner=AgentId.TECHNICAL, minutes=30),
        PhaseSpec(phase=Phase.CLOSING, owner=AgentId.HR, minutes=5),
    ]
    plan = build_plan(InterviewMode.COMPANY, branch=Branch.CS, company_phases=profile)
    assert _phases(plan) == [
        (Phase.INTRO, AgentId.HR, 5),
        (Phase.DSA, AgentId.TECHNICAL, 30),
        (Phase.CLOSING, AgentId.HR, 5),
    ]
    assert plan.time_limit_ms == 40 * MIN


def test_branch_cs_is_dsa_centric() -> None:
    """FR-MODE-4: CS branch is DSA-centric."""
    plan = build_plan(InterviewMode.BRANCH, branch=Branch.CS)
    phases = [s.phase for s in plan.slots]
    assert phases[1] == Phase.DSA
    assert Phase.CODING in phases


def test_branch_ece_has_core_and_dsa() -> None:
    """FR-MODE-4: ECE = core (VLSI/CUDA) + DSA."""
    plan = build_plan(InterviewMode.BRANCH, branch=Branch.ECE)
    phases = [s.phase for s in plan.slots]
    assert Phase.CORE in phases
    assert Phase.DSA in phases
    assert plan.stress_allowed is False


@pytest.mark.parametrize("branch", [Branch.MECH, Branch.OTHER])
def test_branch_mech_has_aptitude_and_core(branch: Branch) -> None:
    """FR-MODE-4: Mech = core + aptitude/IT."""
    plan = build_plan(InterviewMode.BRANCH, branch=branch)
    phases = [s.phase for s in plan.slots]
    assert Phase.APTITUDE in phases
    assert Phase.CORE in phases


def test_blitz_is_tech_and_stress_20_minutes_active_from_start() -> None:
    """FR-MODE-5: Tech + Stress, 20 minutes, stress active from session start."""
    plan = build_plan(InterviewMode.BLITZ, branch=Branch.CS)
    assert _phases(plan) == [(Phase.DSA, AgentId.TECHNICAL, 20)]
    assert plan.agents == {AgentId.TECHNICAL, AgentId.STRESS}
    assert plan.stress_allowed is True
    assert plan.stress_from_ms == 0


def test_slot_index_lookup() -> None:
    plan = build_plan(InterviewMode.FULL_PANEL, branch=Branch.CS)
    assert plan.slot_index(Phase.CODING) == 2
    assert plan.slot_index(Phase.CORE) is None
