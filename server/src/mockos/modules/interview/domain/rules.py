"""Stress Tester interrupt rules (VOICE_PIPELINE.md §4, PRD FR-VOICE-3/4/6). Pure functions."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.interview.domain.models import InterviewStateSnapshot
from mockos.shared.types import Phase


class RulesConfig(BaseModel):
    """Thresholds, built from ``Settings`` by the application layer (never hardcoded here)."""

    model_config = ConfigDict(frozen=True)

    stress_comfort_threshold: float = Field(ge=0, le=1)
    stress_consecutive_turns: int = Field(ge=1)
    stress_long_answer_ms: int = Field(ge=0)
    silence_nudge_ms: int = Field(ge=0)
    silence_skip_ms: int = Field(ge=0)


def consecutive_above(series: Sequence[float], threshold: float, n: int) -> bool:
    """True when the last ``n`` values are strictly greater than ``threshold``."""
    return len(series) >= n and all(value > threshold for value in series[-n:])


def stress_eligible(snap: InterviewStateSnapshot, phase: Phase, now_ms: int) -> bool:
    """Mode, phase and bookkeeping conditions shared by every Stress route."""
    if not snap.plan.stress_allowed or snap.stress_applied:
        return False
    if now_ms < snap.plan.stress_from_ms:
        return False
    return not (phase == Phase.CODING and snap.editor_focused)


def comfort_rule_met(snap: InterviewStateSnapshot, rules: RulesConfig) -> bool:
    """FR-VOICE-3: comfort above threshold for the last N completed turns (EMA per turn)."""
    return consecutive_above(
        snap.comfort_series, rules.stress_comfort_threshold, rules.stress_consecutive_turns
    )


def can_stress_interrupt(
    snap: InterviewStateSnapshot,
    rules: RulesConfig,
    *,
    now_ms: int,
    candidate_speaking_ms: int,
    barge_in_active: bool,
) -> bool:
    """Mid-answer interrupt. The consecutive-comfort condition is always required (FR-VOICE-3).

    TODO(decision): VOICE_PIPELINE §4 reads "long answer OR comfort rule" AND "comfort for >= 2
    turns". The second clause already implies current comfort is high, so the OR alternative is
    redundant. We require the long answer as the mid-answer trigger (it is the only reading that
    uses STRESS_LONG_ANSWER_MS).
    """
    if barge_in_active:  # candidate barge-in always wins (FR-VOICE-4)
        return False
    if not stress_eligible(snap, snap.phase, now_ms):
        return False
    if candidate_speaking_ms <= rules.stress_long_answer_ms:
        return False
    return comfort_rule_met(snap, rules)


def stress_still_warranted(
    snap: InterviewStateSnapshot, rules: RulesConfig, *, now_ms: int
) -> bool:
    """A deferred stress interrupt is executed only while comfort still exceeds the threshold."""
    if not stress_eligible(snap, snap.phase, now_ms):
        return False
    return snap.comfort_level > rules.stress_comfort_threshold
