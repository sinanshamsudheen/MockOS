"""interview public facade: the ONLY thing other modules may import from interview.

Audio-path methods (called from Pipecat processors in ``voice``) are **synchronous**: they
read/mutate in-memory ``InterviewState`` only and schedule persistence/evaluation with
``shared.tasks.fire_and_forget``. They never await network or DB I/O (CODING_STANDARDS §1.4).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import (
    AgentId,
    Branch,
    EndReason,
    InterviewMode,
    Phase,
    Pose,
    SessionId,
    SessionStatus,
    Speaker,
    UserId,
)


class _Dto(BaseModel):
    model_config = ConfigDict(frozen=True)


class SessionAccess(_Dto):
    """Ownership/status view of a session (used for authorization in other modules)."""

    session_id: SessionId
    user_id: UserId
    status: SessionStatus
    mode: InterviewMode
    company_slug: str | None
    branch: Branch
    phase: Phase | None  # current phase when live, else last known
    session_ms: int | None  # current session-relative time when live
    created_at: datetime
    corpus_eligible: bool
    claimed_complexity: str | None = None  # latest complexity claim from the evaluator


class LiveSession(_Dto):
    """Returned when voice attaches a pipeline to a session."""

    session_id: SessionId
    user_id: UserId
    mode: InterviewMode
    company_slug: str | None
    branch: Branch
    resumed_from_ms: int  # 0 for a fresh session
    time_limit_ms: int


class WordTiming(_Dto):
    word: str
    start_ms: int  # session-relative
    end_ms: int
    confidence: float = Field(ge=0, le=1)


class TranscriptAppend(_Dto):
    speaker: Speaker
    text: str
    start_ms: int
    end_ms: int
    interrupted: bool = False
    words: list[WordTiming] = Field(default_factory=list)  # candidate turns only


class TurnSignals(_Dto):
    """Cheap signals available at EagerEndOfTurn / EndOfTurn (no I/O)."""

    now_ms: int
    eager: bool = False
    handoff_to: AgentId | None = None  # handoff tag parsed from the previous agent turn
    silence_ms: int = 0


RouteReason = Literal[
    "deferred_stress",
    "stress_rule",
    "pending_code_result",
    "phase_owner",
    "handoff",
    "silence_nudge",
    "silence_skip",
    "default",
]


class Route(_Dto):
    agent: AgentId
    reason: RouteReason
    pose: Pose
    phase: Phase
    is_stress_interrupt: bool = False


class HistoryMessage(_Dto):
    role: Literal["system", "user", "assistant"]
    content: str


class AgentTurnPlan(_Dto):
    """Everything the voice pipeline needs to speak the committed route."""

    agent: AgentId
    system_prompt: str
    voice_id: str
    pose: Pose
    history: list[HistoryMessage]  # shared transcript, speaker-labelled, candidate text tagged


class TurnLatency(_Dto):
    """Per-turn timings recorded by voice (ARCHITECTURE.md §7). Session-relative ms."""

    eot_ms: int
    first_audio_ms: int | None = None
    eager_eot_ms: int | None = None
    speculation_hit: bool = False


class InterviewFacade(Protocol):
    # --- authorization / lookups (async; off the audio path) ------------------------
    async def get_session_access(self, session_id: SessionId) -> SessionAccess | None: ...

    async def attach_pipeline(self, session_id: SessionId, user_id: UserId) -> LiveSession:
        """Validate ownership + status (created/active/resuming), load or create the live
        ``InterviewState`` and mark the session active. Raises typed errors (not found /
        conflict) on failure."""
        ...

    async def end_session(self, session_id: SessionId, reason: EndReason) -> None: ...

    async def on_transport_disconnected(self, session_id: SessionId) -> None:
        """Start the reconnect grace timer (RECONNECT_GRACE_S); then checkpoint +
        ``interrupted``."""
        ...

    async def on_transport_connected(self, session_id: SessionId) -> None: ...

    # --- audio path (sync, in-memory only) -------------------------------------------
    def decide_next_speaker(self, session_id: SessionId, signals: TurnSignals) -> Route:
        """Pure router over the state as of the last completed turn (< 5 ms)."""
        ...

    def commit_route(self, session_id: SessionId, route: Route, now_ms: int) -> AgentTurnPlan:
        """Apply the route (stress flags, active agent, phase transitions between turns),
        record a deterministic ``route`` thought event and build the agent prompt."""
        ...

    def append_transcript(self, session_id: SessionId, segment: TranscriptAppend) -> int:
        """Append to the in-memory transcript and return its ``seq``. Persists, scores
        (candidate turns) and checkpoints in the background."""
        ...

    def record_barge_in(self, session_id: SessionId, now_ms: int) -> None: ...

    def can_stress_interrupt(
        self, session_id: SessionId, candidate_speaking_ms: int, now_ms: int
    ) -> bool:
        """``interview.domain.rules.can_stress_interrupt`` on the current state."""
        ...

    def stress_still_warranted(self, session_id: SessionId) -> bool: ...

    def record_stress_deferred(self, session_id: SessionId, now_ms: int) -> None: ...

    def set_editor_focus(self, session_id: SessionId, focused: bool) -> None: ...

    def time_left_ms(self, session_id: SessionId, now_ms: int) -> int: ...

    def last_agent_utterance(self, session_id: SessionId) -> tuple[AgentId, str] | None:
        """For ``candidate.request_repeat``."""
        ...

    # --- background / event-driven ---------------------------------------------------
    async def inject_code_result(
        self, session_id: SessionId, submission_id: UUID, summary_block: str
    ) -> None:
        """Store a pending code result so the router prioritises the Technical Lead."""
        ...

    async def apply_turn_score(
        self, session_id: SessionId, seq: int, quality: float, comfort: float
    ) -> None: ...

    async def active_session_count(self) -> int: ...

    # --- additions for voice (audio path: synchronous, in-memory only) ---------------
    def record_turn_latency(self, session_id: SessionId, record: TurnLatency) -> None:
        """Collected per session; aggregated into ``interview_sessions.latency_stats``."""
        ...

    def add_usage(self, session_id: SessionId, llm_tokens: int, tts_chars: int) -> None:
        """Add LLM token / TTS character usage. Crossing a budget moves the session to CLOSING
        at the next turn boundary (NFR-COST-1)."""
        ...

    def signal_topic_exhausted(self, session_id: SessionId) -> None:
        """The current phase owner has no more to cover; the phase ends at the next boundary."""
        ...
