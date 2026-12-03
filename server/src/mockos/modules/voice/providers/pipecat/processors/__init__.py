"""Pipecat processors for the voice pipeline (VOICE_PIPELINE.md §1.1)."""

from mockos.modules.voice.providers.pipecat.processors.agent_switcher import AgentSwitcher
from mockos.modules.voice.providers.pipecat.processors.interrupt_arbiter import InterruptArbiter
from mockos.modules.voice.providers.pipecat.processors.match_policy import SpeculationMatchPolicy
from mockos.modules.voice.providers.pipecat.processors.observers import (
    TranscriptObserver,
    TurnLatencyObserver,
)
from mockos.modules.voice.providers.pipecat.processors.silence_timer import SilenceTimer
from mockos.modules.voice.providers.pipecat.processors.speculative_turn import (
    SpeculativeTurnProcessor,
)
from mockos.modules.voice.providers.pipecat.processors.spoken_guardrail import SpokenGuardrail

__all__ = [
    "AgentSwitcher",
    "InterruptArbiter",
    "SilenceTimer",
    "SpeculationMatchPolicy",
    "SpeculativeTurnProcessor",
    "SpokenGuardrail",
    "TranscriptObserver",
    "TurnLatencyObserver",
]
