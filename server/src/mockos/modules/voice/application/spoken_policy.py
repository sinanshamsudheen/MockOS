"""``SpokenPolicy`` over the agents module's guardrail (AI_AGENTS.md §8)."""

from __future__ import annotations

from mockos.modules.agents.application.public import AgentsFacade
from mockos.shared.types import AgentId

#: Appended to the context once when a reply trips the deny-list. Prompt text lives here, not
#: in the Pipecat glue.
REGENERATE_INSTRUCTION = (
    "Your previous reply broke the interview's conduct rules. Reply again with one short, "
    "neutral, professional sentence that stays on the candidate's technical or behavioural answer "
    "and does not mention personal attributes."
)


class AgentsSpokenPolicy:
    regenerate_instruction: str = REGENERATE_INSTRUCTION

    def __init__(self, agents: AgentsFacade) -> None:
        self._agents = agents

    def is_blocked(self, agent: AgentId, text: str) -> bool:
        return self._agents.postprocess_spoken(agent, text).blocked
