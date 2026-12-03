"""Stress deny-list on spoken output (AI_AGENTS.md §8): cancel, regenerate once with a stricter
instruction, drop a second hit. Uses run_test with scripted LLM frames."""

from __future__ import annotations

from collections.abc import Sequence

from pipecat.frames.frames import (
    Frame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
)
from pipecat.tests.utils import SleepFrame, run_test

from mockos.modules.voice.providers.pipecat.processors.spoken_guardrail import SpokenGuardrail
from mockos.modules.voice.providers.pipecat.route_state import TurnRouteState
from mockos.shared.types import AgentId

from .processor_fakes import SPEECH


class DenyWord:
    """Blocks any text containing ``bad`` (stands in for agents.postprocess_spoken.blocked)."""

    regenerate_instruction = "STRICTER"

    def __init__(self) -> None:
        self.calls: list[tuple[AgentId, str]] = []

    def is_blocked(self, agent: AgentId, text: str) -> bool:
        self.calls.append((agent, text))
        return "bad" in text


def _texts(frames: Sequence[Frame]) -> list[str]:
    return [f.text for f in frames if isinstance(f, LLMTextFrame)]


async def test_denylist_hit_cancels_and_regenerates_once() -> None:
    """AI_AGENTS §8: a deny-list hit interrupts the reply and asks for one stricter regeneration;
    the blocked text is never spoken."""
    policy = DenyWord()
    regen: list[str] = []

    async def regenerate(instruction: str) -> None:
        regen.append(instruction)

    guardrail = SpokenGuardrail(
        speech=SPEECH, route_state=TurnRouteState(), policy=policy, regenerate=regenerate
    )
    down, _ = await run_test(
        guardrail,
        frames_to_send=[
            LLMFullResponseStartFrame(),
            LLMTextFrame("That was a bad"),
            LLMTextFrame(" idea, candidate."),
            LLMFullResponseEndFrame(),
            # Interruptions discard queued data frames; the regenerated reply arrives later.
            SleepFrame(sleep=0.05),
            LLMFullResponseStartFrame(),
            LLMTextFrame("Tell me about your trie."),
            LLMFullResponseEndFrame(),
        ],
    )
    assert regen == ["STRICTER"]
    assert any(isinstance(f, InterruptionFrame) for f in down)
    assert _texts(down) == ["Tell me about your trie."]


async def test_second_denylist_hit_is_dropped_without_another_regeneration() -> None:
    """One regeneration per candidate turn: a second hit is silent, never a loop."""
    regen: list[str] = []

    async def regenerate(instruction: str) -> None:
        regen.append(instruction)

    guardrail = SpokenGuardrail(
        speech=SPEECH, route_state=TurnRouteState(), policy=DenyWord(), regenerate=regenerate
    )
    down, _ = await run_test(
        guardrail,
        frames_to_send=[
            LLMFullResponseStartFrame(),
            LLMTextFrame("bad"),
            LLMFullResponseEndFrame(),
            LLMFullResponseStartFrame(),
            LLMTextFrame("still bad"),
            LLMFullResponseEndFrame(),
        ],
    )
    assert regen == ["STRICTER"]
    assert _texts(down) == []


async def test_clean_reply_is_passed_and_does_not_regenerate() -> None:
    regen: list[str] = []

    async def regenerate(instruction: str) -> None:
        regen.append(instruction)

    guardrail = SpokenGuardrail(
        speech=SPEECH, route_state=TurnRouteState(), policy=DenyWord(), regenerate=regenerate
    )
    down, _ = await run_test(
        guardrail,
        frames_to_send=[
            LLMFullResponseStartFrame(),
            LLMTextFrame("Walk me through it."),
            LLMFullResponseEndFrame(),
        ],
    )
    assert regen == []
    assert _texts(down) == ["Walk me through it."]
