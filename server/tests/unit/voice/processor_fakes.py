"""Recording TurnRouter fake + passthrough processor for frame-level processor tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID, uuid4

from pipecat.frames.frames import Frame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from mockos.modules.voice.application.ports import (
    RouteDecision,
    SpeechConfig,
    TranscriptSegment,
    TurnPlan,
    TurnRecord,
)
from mockos.shared.clock import SessionClock
from mockos.shared.types import AgentId, Phase, Pose, SessionId, UserId, new_id

SPEECH = SpeechConfig(
    flux_model="m",
    eager_eot_threshold=0.55,
    eot_threshold=0.7,
    eot_timeout_ms=5000,
    keyterms=(),
    speculation_min_confidence=0.7,
    speculation_max_filler_append=3,
    fillers=("um", "so", "yeah"),
    audio_in_sample_rate=16000,
    tts_first_byte_timeout_s=2.0,
    silence_nudge_ms=8000,
    silence_skip_ms=30000,
    spoken_max_words=60,
    llm_model="m",
    tts_model="t",
    llm_retry_backoff_s=(0.2, 0.5, 1.2),
    llm_retry_after_cap_s=60.0,
)


@dataclass
class DecideCall:
    now_ms: int
    eager: bool
    silence_ms: int


@dataclass
class RecordingTurns:
    """Implements ``TurnRouter`` in memory and records every call."""

    owner: UserId
    session_id: SessionId
    route_agent: AgentId = AgentId.TECHNICAL
    can_stress: bool = False
    warranted: bool = True
    last_utterance: tuple[AgentId, str] | None = None
    barge_ins: list[int] = field(default_factory=list)
    deferred: list[int] = field(default_factory=list)
    decide_calls: list[DecideCall] = field(default_factory=list)
    commits: list[RouteDecision] = field(default_factory=list)
    latency: list[TurnRecord] = field(default_factory=list)
    usage: list[tuple[int, int]] = field(default_factory=list)
    transcripts: list[TranscriptSegment] = field(default_factory=list)

    def decide_route(
        self, session_id: SessionId, *, now_ms: int, eager: bool, silence_ms: int
    ) -> RouteDecision:
        self.decide_calls.append(DecideCall(now_ms=now_ms, eager=eager, silence_ms=silence_ms))
        return RouteDecision(
            agent=self.route_agent,
            reason="stress_rule" if self.route_agent == AgentId.STRESS else "phase_owner",
            pose=Pose.IDLE,
            phase=Phase.DSA,
        )

    def commit_route(self, session_id: SessionId, decision: RouteDecision, now_ms: int) -> TurnPlan:
        self.commits.append(decision)
        return TurnPlan(
            agent=decision.agent,
            system_prompt=f"prompt:{decision.agent}",
            voice_id=f"voice:{decision.agent}",
            pose=decision.pose,
        )

    def can_stress_interrupt(
        self, session_id: SessionId, candidate_speaking_ms: int, now_ms: int
    ) -> bool:
        return self.can_stress

    def stress_still_warranted(self, session_id: SessionId) -> bool:
        return self.warranted

    def record_barge_in(self, session_id: SessionId, now_ms: int) -> None:
        self.barge_ins.append(now_ms)

    def record_stress_deferred(self, session_id: SessionId, now_ms: int) -> None:
        self.deferred.append(now_ms)

    def append_transcript(self, session_id: SessionId, segment: TranscriptSegment) -> int:
        self.transcripts.append(segment)
        return len(self.transcripts)

    def last_agent_utterance(self, session_id: SessionId) -> tuple[AgentId, str] | None:
        return self.last_utterance

    def record_turn_latency(self, session_id: SessionId, record: TurnRecord) -> None:
        self.latency.append(record)

    def add_usage(self, session_id: SessionId, llm_tokens: int, tts_chars: int) -> None:
        self.usage.append((llm_tokens, tts_chars))


class Passthrough(FrameProcessor):
    """Forwards every frame; used as the processor under test for observer tests."""

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        await self.push_frame(frame, direction)


class FakeClock(SessionClock):
    def __init__(self) -> None:
        super().__init__()
        self.t = 0

    def now_ms(self) -> int:
        return self.t


def ids() -> tuple[SessionId, UserId, UUID]:
    return SessionId(new_id()), UserId(new_id()), uuid4()
