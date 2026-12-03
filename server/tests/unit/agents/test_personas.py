"""Persona data (AI_AGENTS.md §2): distinct mandates, poses per persona, only Stress interrupts."""

from __future__ import annotations

import pytest

from mockos.modules.agents.domain.personas import PERSONAS, Persona, get_persona
from mockos.shared.types import AgentId, Pose


def test_every_speaking_agent_has_a_persona() -> None:
    """AI_AGENTS §2: a persona exists for each speaking agent."""
    assert set(PERSONAS) == set(AgentId)


def test_mandates_are_distinct() -> None:
    """AI_AGENTS §2: each persona has its own mandate text."""
    mandates = [p.mandate for p in PERSONAS.values()]
    assert len(set(mandates)) == len(mandates)


def test_only_stress_tester_can_interrupt() -> None:
    """AI_AGENTS §2: interruption is reserved for the Stress Tester (VOICE_PIPELINE §4)."""
    interrupters = {agent for agent, p in PERSONAS.items() if p.can_interrupt}
    assert interrupters == {AgentId.STRESS}


@pytest.mark.parametrize(
    ("agent", "allowed"),
    [
        (AgentId.TECHNICAL, {Pose.IDLE, Pose.THINKING, Pose.SKEPTICAL, Pose.IMPRESSED}),
        (AgentId.HR, {Pose.IDLE, Pose.ENGAGED, Pose.CONCERNED, Pose.IMPRESSED}),
        (AgentId.STRESS, {Pose.SKEPTICAL, Pose.AGGRESSIVE}),
    ],
)
def test_allowed_poses_match_spec(agent: AgentId, allowed: set[Pose]) -> None:
    """FR-UI-3: poses per agent match AI_AGENTS.md §2."""
    assert set(get_persona(agent).allowed_poses) == allowed


def test_stress_default_pose_is_skeptical() -> None:
    """FR-UI-3: Stress Tester defaults to skeptical."""
    assert get_persona(AgentId.STRESS).default_pose is Pose.SKEPTICAL


def test_voice_setting_keys_map_to_settings_fields() -> None:
    """FR-VOICE-5: each speaking agent points at its own voice setting."""
    keys = {p.voice_setting_key for p in PERSONAS.values()}
    assert keys == {"VOICE_ID_TECH", "VOICE_ID_HR", "VOICE_ID_STRESS"}


def test_default_pose_must_be_allowed() -> None:
    with pytest.raises(ValueError, match="default pose"):
        Persona(
            id=AgentId.HR,
            display_name="x",
            role_title="x",
            mandate="x",
            operational_bounds=(),
            style="x",
            voice_setting_key="VOICE_ID_HR",
            allowed_poses=(Pose.IDLE,),
            default_pose=Pose.AGGRESSIVE,
            can_interrupt=False,
        )
