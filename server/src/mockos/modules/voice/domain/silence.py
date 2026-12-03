"""Silence escalation after an agent question (FR-VOICE-6, VOICE_PIPELINE.md §9).

Pure: the caller measures silence; this only maps it to a stage. The Stress Tester never
handles a nudge (routing enforces that).
"""

from __future__ import annotations

from typing import Literal

SilenceStage = Literal["nudge", "skip"]


def silence_stage(silence_ms: int, *, nudge_ms: int, skip_ms: int) -> SilenceStage | None:
    if silence_ms >= skip_ms:
        return "skip"
    if silence_ms >= nudge_ms:
        return "nudge"
    return None
