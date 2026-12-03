"""Custom Pipecat frames for voice control flow (commands and timer stages)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pipecat.frames.frames import ControlFrame, SystemFrame


@dataclass
class StartIntroFrame(ControlFrame):
    """client.ready: the first agent turn of the session."""


@dataclass
class RepeatLastFrame(ControlFrame):
    """candidate.request_repeat: replay the last agent utterance."""


@dataclass
class SilenceElapsedFrame(ControlFrame):
    """Silence after an agent turn reached a stage (FR-VOICE-6)."""

    stage: Literal["nudge", "skip"]
    silence_ms: int


@dataclass
class StressInterruptRequestFrame(SystemFrame):
    """The Stress Tester asks to cut in on a long candidate answer (FR-VOICE-3)."""

    candidate_speaking_ms: int


@dataclass
class StressCommitFrame(ControlFrame):
    """Commit the pending stress route now (executed or deferred-and-still-warranted)."""
