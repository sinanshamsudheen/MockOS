"""Shared builders for interview unit tests (pure domain objects, no I/O)."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

import pytest

from mockos.modules.interview.domain.models import InterviewState
from mockos.modules.interview.domain.modes import build_plan
from mockos.modules.interview.domain.rules import RulesConfig
from mockos.shared.types import AgentId, Branch, FocusTopic, InterviewMode, Phase

SESSION = UUID("00000000-0000-7000-8000-000000000001")
MIN = 60_000

RULES = RulesConfig(
    stress_comfort_threshold=0.85,
    stress_consecutive_turns=2,
    stress_long_answer_ms=75_000,
    silence_nudge_ms=8_000,
    silence_skip_ms=30_000,
)


@pytest.fixture
def rules() -> RulesConfig:
    return RULES


@pytest.fixture
def make_state() -> Callable[..., InterviewState]:
    def _make(
        mode: InterviewMode = InterviewMode.FULL_PANEL,
        *,
        branch: Branch = Branch.CS,
        focus: FocusTopic | None = None,
        comfort: tuple[float, ...] = (),
        alpha: float = 0.5,
        phase_index: int = 0,
        phase_started_at_ms: int = 0,
        phase_turns: int = 0,
    ) -> InterviewState:
        state = InterviewState(
            session_id=SESSION,
            mode=mode,
            branch=branch,
            plan=build_plan(mode, branch=branch, focus_topic=focus),
            comfort_alpha=alpha,
        )
        state.comfort_history = list(comfort)
        state.phase_index = phase_index
        state.phase_started_at_ms = phase_started_at_ms
        state.phase_turns = phase_turns
        return state

    return _make


def phase_index_of(state: InterviewState, phase: Phase) -> int:
    index = state.plan.slot_index(phase)
    assert index is not None, f"{phase} not in plan"
    return index


__all__ = ["MIN", "RULES", "SESSION", "AgentId", "phase_index_of"]
