"""Interview domain model: mode plans, the mutable ``InterviewState`` and its frozen snapshot.

Times are session-relative milliseconds. ``comfort_level`` is the exponential moving average
of ``comfort_history`` (AI_AGENTS.md §5); the router and rules read the immutable snapshot.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import AgentId, Branch, InterviewMode, Phase


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class PhaseSlot(_Frozen):
    phase: Phase
    owner: AgentId
    duration_ms: int = Field(gt=0)


class ModePlan(_Frozen):
    """Phase list and agent roster for one session (persisted in ``interview_sessions.config``)."""

    mode: InterviewMode
    slots: tuple[PhaseSlot, ...] = Field(min_length=1)
    agents: frozenset[AgentId]
    stress_allowed: bool
    stress_from_ms: int = Field(default=0, ge=0)

    @property
    def time_limit_ms(self) -> int:
        return sum(slot.duration_ms for slot in self.slots)

    def slot_index(self, phase: Phase) -> int | None:
        for index, slot in enumerate(self.slots):
            if slot.phase == phase:
                return index
        return None


class CodeResultSummary(_Frozen):
    submission_id: UUID
    summary_block: str


class CachedQuestion(_Frozen):
    id: UUID
    prompt: str
    topic: str
    reference_notes: str | None = None


def ema_series(history: Sequence[float], alpha: float) -> list[float]:
    """Running exponential moving average after each element (``ema_0 = x_0``)."""
    out: list[float] = []
    current: float | None = None
    for value in history:
        current = value if current is None else alpha * value + (1 - alpha) * current
        out.append(current)
    return out


def ema_last(history: Sequence[float], alpha: float) -> float:
    series = ema_series(history, alpha)
    return series[-1] if series else 0.0


class InterviewStateSnapshot(_Frozen):
    """Immutable view the router and rules read (built by ``InterviewState.snapshot``)."""

    plan: ModePlan
    phase_index: int
    phase_started_at_ms: int
    phase_turns: int
    topic_exhausted: bool
    force_closing: bool
    active_agent: AgentId | None
    comfort_history: tuple[float, ...]
    comfort_alpha: float
    stress_applied: bool
    stress_deferred: bool
    editor_focused: bool
    pending_code_result: bool

    @property
    def phase(self) -> Phase:
        return self.plan.slots[self.phase_index].phase

    @property
    def owner(self) -> AgentId:
        return self.plan.slots[self.phase_index].owner

    @property
    def comfort_series(self) -> list[float]:
        """EMA value after each completed candidate turn (the per-turn ``comfort_level``)."""
        return ema_series(self.comfort_history, self.comfort_alpha)

    @property
    def comfort_level(self) -> float:
        return ema_last(self.comfort_history, self.comfort_alpha)


class InterviewState(BaseModel):
    """Mutable, owned by one session task. Checkpointed as JSON after every completed turn."""

    session_id: UUID
    mode: InterviewMode
    branch: Branch
    company_slug: str | None = None
    plan: ModePlan
    comfort_alpha: float = Field(default=0.5, gt=0, le=1)
    phase_index: int = 0
    phase_started_at_ms: int = 0
    phase_turns: int = 0
    topic_exhausted: bool = False
    force_closing: bool = False
    active_agent: AgentId | None = None
    turn_seq: int = 0
    last_ms: int = 0
    comfort_history: list[float] = Field(default_factory=list)
    quality_history: list[float] = Field(default_factory=list)
    scored_seqs: list[int] = Field(default_factory=list)
    stress_applied: bool = False
    stress_deferred: bool = False
    editor_focused: bool = False
    pending_code_result: CodeResultSummary | None = None
    upcoming_questions: list[CachedQuestion] = Field(default_factory=list)
    asked_question_ids: list[UUID] = Field(default_factory=list)
    candidate_profile: str | None = None
    silence_started_at_ms: int | None = None

    @property
    def phase(self) -> Phase:
        return self.plan.slots[self.phase_index].phase

    @property
    def comfort_level(self) -> float:
        return ema_last(self.comfort_history, self.comfort_alpha)

    def record_score(self, seq: int, quality: float, comfort: float) -> bool:
        """Apply a turn score once per seq. Returns False for a duplicate (idempotent)."""
        if seq in self.scored_seqs:
            return False
        self.scored_seqs.append(seq)
        self.quality_history.append(quality)
        self.comfort_history.append(comfort)
        return True

    def snapshot(self) -> InterviewStateSnapshot:
        return InterviewStateSnapshot(
            plan=self.plan,
            phase_index=self.phase_index,
            phase_started_at_ms=self.phase_started_at_ms,
            phase_turns=self.phase_turns,
            topic_exhausted=self.topic_exhausted,
            force_closing=self.force_closing,
            active_agent=self.active_agent,
            comfort_history=tuple(self.comfort_history),
            comfort_alpha=self.comfort_alpha,
            stress_applied=self.stress_applied,
            stress_deferred=self.stress_deferred,
            editor_focused=self.editor_focused,
            pending_code_result=self.pending_code_result is not None,
        )
