"""AgentsSpokenPolicy delegates the stress deny-list to agents.postprocess_spoken (AI_AGENTS §8)."""

from __future__ import annotations

from typing import cast

from mockos.modules.agents.application.public import AgentsFacade, SpokenOutput
from mockos.modules.voice.application.spoken_policy import (
    REGENERATE_INSTRUCTION,
    AgentsSpokenPolicy,
)
from mockos.shared.types import AgentId


class _Agents:
    def __init__(self) -> None:
        self.calls: list[tuple[AgentId, str]] = []

    def postprocess_spoken(self, agent: AgentId, text: str) -> SpokenOutput:
        self.calls.append((agent, text))
        return SpokenOutput(text=text, blocked="forbidden" in text)


def test_blocked_flag_comes_from_agents_postprocess_spoken() -> None:
    agents = _Agents()
    policy = AgentsSpokenPolicy(cast(AgentsFacade, agents))
    assert policy.is_blocked(AgentId.STRESS, "a forbidden remark") is True
    assert policy.is_blocked(AgentId.STRESS, "a fair question") is False
    assert agents.calls[0] == (AgentId.STRESS, "a forbidden remark")


def test_regeneration_instruction_is_the_stricter_prompt() -> None:
    assert (
        AgentsSpokenPolicy(cast(AgentsFacade, _Agents())).regenerate_instruction
        == REGENERATE_INSTRUCTION
    )
    assert "personal attributes" in REGENERATE_INSTRUCTION
