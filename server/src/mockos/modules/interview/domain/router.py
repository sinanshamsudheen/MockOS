"""Deterministic next-speaker router (AI_AGENTS.md §4). Pure, < 5 ms (NFR-LAT-3).

Order, highest first:
1. Silence skip (>= silence_skip_ms): current agent offers to move on (never Stress).
2. Silence nudge (>= silence_nudge_ms): HR breather, or the phase owner when HR is absent.
   Silence outranks every Stress rule (FR-VOICE-6).
3. Deferred stress interrupt still warranted -> Stress.
4. Stress rule (comfort above threshold for N consecutive turns, not yet applied) -> Stress.
5. Pending code result -> Technical Lead (FR-CODE-4).
6. Valid handoff from the previous agent (target on the panel, never Stress) -> target.
7. Phase owner (opening turn of a phase, or the default fallback).

TODO(decision): AI_AGENTS §4 lists "phase owner" at 4 before handoff and silence at 5-6, which
makes them unreachable. The phase owner is treated as the baseline (step 7); handoff and silence
override it, as the spec intends.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.interview.domain.models import InterviewStateSnapshot
from mockos.modules.interview.domain.phases import effective_phase_index
from mockos.modules.interview.domain.rules import (
    RulesConfig,
    comfort_rule_met,
    stress_eligible,
    stress_still_warranted,
)
from mockos.shared.types import AgentId, Phase

DomainRouteReason = Literal[
    "deferred_stress",
    "stress_rule",
    "pending_code_result",
    "phase_owner",
    "handoff",
    "silence_nudge",
    "silence_skip",
    "default",
]


class RouterSignals(BaseModel):
    model_config = ConfigDict(frozen=True)

    now_ms: int = Field(ge=0)
    handoff_to: AgentId | None = None
    silence_ms: int = Field(default=0, ge=0)


class RouteDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    agent: AgentId
    reason: DomainRouteReason
    phase: Phase
    is_stress_interrupt: bool = False


def _silence_route(
    snap: InterviewStateSnapshot,
    signals: RouterSignals,
    rules: RulesConfig,
    phase: Phase,
    owner: AgentId,
) -> RouteDecision | None:
    if signals.silence_ms >= rules.silence_skip_ms:
        current = snap.active_agent or owner
        if current == AgentId.STRESS:
            current = owner
        return RouteDecision(agent=current, reason="silence_skip", phase=phase)
    if signals.silence_ms >= rules.silence_nudge_ms:
        nudge = AgentId.HR if AgentId.HR in snap.plan.agents else owner
        return RouteDecision(agent=nudge, reason="silence_nudge", phase=phase)
    return None


def decide_next_speaker(
    snap: InterviewStateSnapshot, signals: RouterSignals, rules: RulesConfig
) -> RouteDecision:
    index = effective_phase_index(snap, signals.now_ms)
    slot = snap.plan.slots[index]
    phase, owner = slot.phase, slot.owner

    silence = _silence_route(snap, signals, rules, phase, owner)
    if silence is not None:
        return silence

    if snap.stress_deferred and stress_still_warranted(snap, rules, now_ms=signals.now_ms):
        return RouteDecision(
            agent=AgentId.STRESS, reason="deferred_stress", phase=phase, is_stress_interrupt=True
        )

    if (
        stress_eligible(snap, phase, signals.now_ms)
        and comfort_rule_met(snap, rules)
        and AgentId.STRESS in snap.plan.agents
    ):
        return RouteDecision(
            agent=AgentId.STRESS, reason="stress_rule", phase=phase, is_stress_interrupt=True
        )

    if snap.pending_code_result and AgentId.TECHNICAL in snap.plan.agents:
        return RouteDecision(agent=AgentId.TECHNICAL, reason="pending_code_result", phase=phase)

    handoff = signals.handoff_to
    if handoff is not None and handoff != AgentId.STRESS and handoff in snap.plan.agents:
        return RouteDecision(agent=handoff, reason="handoff", phase=phase)

    reason: DomainRouteReason = "phase_owner" if snap.phase_turns == 0 else "default"
    return RouteDecision(agent=owner, reason=reason, phase=phase)
