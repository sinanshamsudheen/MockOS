"""voice ports: Protocols implemented by ``providers/pipecat`` and wired in ``bootstrap.py``.

Nothing here imports Pipecat or the api layer. Connection and runtime handles are opaque
(``object``) to the application layer.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.interview.application.public import LiveSession
from mockos.modules.voice.application.messages import ServerPayload
from mockos.modules.voice.application.public import IceServerDto
from mockos.shared.types import AgentId, Phase, Pose, SessionId, Speaker, UserId


class _Dto(BaseModel):
    model_config = ConfigDict(frozen=True)


class OfferRequest(_Dto):
    """SmallWebRTC offer, mirroring ``SmallWebRTCRequest`` field names (API.md §4.2)."""

    sdp: str
    type: Literal["offer"]
    pc_id: str | None = None
    restart_pc: bool | None = None
    request_data: dict[str, object] | None = None


class OfferAnswer(_Dto):
    sdp: str
    type: Literal["answer"]
    pc_id: str


class IceCandidateIn(_Dto):
    candidate: str
    sdp_mid: str
    sdp_mline_index: int


class IceCandidatesRequest(_Dto):
    pc_id: str
    candidates: list[IceCandidateIn] = Field(max_length=64)


ClientCommandKind = Literal[
    "client.ready", "editor.focus", "candidate.request_repeat", "candidate.end_session"
]
RuntimeCommand = Literal["start_intro", "repeat_last"]


class ClientCommand(_Dto):
    kind: ClientCommandKind
    focused: bool | None = None


class RuntimeHooks(Protocol):
    """Called by a running pipeline; implemented by ``VoiceService``."""

    async def on_client_command(self, session_id: SessionId, command: ClientCommand) -> None: ...

    async def on_transport_connected(self, session_id: SessionId) -> None: ...

    async def on_transport_disconnected(self, session_id: SessionId) -> None: ...


class SessionRuntime(Protocol):
    """One live interview pipeline. ``run`` returns when the pipeline ends."""

    async def run(self) -> None: ...

    async def send(self, payload: ServerPayload) -> None:
        """Queue an RTVI server message to the client."""
        ...

    async def command(self, command: RuntimeCommand) -> None: ...

    async def stop(self) -> None: ...


class SpeechConfig(_Dto):
    """Speech-side tunables resolved from ``Settings`` by bootstrap (no literals in code)."""

    flux_model: str
    eager_eot_threshold: float
    eot_threshold: float
    eot_timeout_ms: int
    keyterms: tuple[str, ...]
    speculation_min_confidence: float
    speculation_max_filler_append: int
    fillers: tuple[str, ...]
    audio_in_sample_rate: int
    tts_first_byte_timeout_s: float
    silence_nudge_ms: int
    silence_skip_ms: int
    spoken_max_words: int
    llm_model: str
    tts_model: str
    llm_retry_backoff_s: tuple[float, ...]
    llm_retry_after_cap_s: float


class SessionBinding(_Dto):
    session_id: SessionId
    user_id: UserId
    live: LiveSession
    speech: SpeechConfig


class SessionRuntimeFactory(Protocol):
    def create(
        self, binding: SessionBinding, connection: object, hooks: RuntimeHooks
    ) -> SessionRuntime: ...


PeerConnectedCallback = Callable[[str, object], Awaitable[None]]


class SignalingPort(Protocol):
    """SmallWebRTC signaling. ``ice_servers`` are this session's ephemeral TURN servers.
    ``on_new_connection(pc_id, connection)`` is awaited only for a new ``pc_id``; exceptions
    raised there are swallowed by the transport, so callers must validate before signaling."""

    async def handle_offer(
        self,
        request: OfferRequest,
        ice_servers: Sequence[IceServerDto],
        on_new_connection: PeerConnectedCallback,
    ) -> OfferAnswer: ...

    async def add_ice_candidates(
        self, pc_id: str, candidates: Sequence[IceCandidateIn]
    ) -> None: ...

    async def release(self, pc_id: str) -> None:
        """Forget a peer connection once its pipeline has ended."""
        ...

    async def close(self) -> None: ...


# --- turn routing (providers depend on these, never on the interview module) ------------


class RouteDecision(_Dto):
    agent: AgentId
    reason: str
    pose: Pose
    phase: Phase
    is_stress_interrupt: bool = False


class TurnPlan(_Dto):
    agent: AgentId
    system_prompt: str
    voice_id: str
    pose: Pose


class WordTime(_Dto):
    word: str
    start_ms: int
    end_ms: int
    confidence: float = Field(ge=0, le=1)


class TranscriptSegment(_Dto):
    speaker: Speaker
    text: str
    start_ms: int
    end_ms: int
    interrupted: bool = False
    words: tuple[WordTime, ...] = ()


class TurnRecord(_Dto):
    """One turn's latency, session-relative ms (ARCHITECTURE.md §7)."""

    eot_ms: int
    first_audio_ms: int | None = None
    eager_eot_ms: int | None = None
    speculation_hit: bool = False


class TurnRouter(Protocol):
    """What the Pipecat processors need from the interview module. Implemented by
    ``InterviewTurnRouter`` (application layer) over ``InterviewFacade``. Audio-path methods
    are synchronous and in-memory."""

    def decide_route(
        self, session_id: SessionId, *, now_ms: int, eager: bool, silence_ms: int
    ) -> RouteDecision: ...

    def commit_route(
        self, session_id: SessionId, decision: RouteDecision, now_ms: int
    ) -> TurnPlan: ...

    def can_stress_interrupt(
        self, session_id: SessionId, candidate_speaking_ms: int, now_ms: int
    ) -> bool: ...

    def stress_still_warranted(self, session_id: SessionId) -> bool: ...

    def record_barge_in(self, session_id: SessionId, now_ms: int) -> None: ...

    def record_stress_deferred(self, session_id: SessionId, now_ms: int) -> None: ...

    def append_transcript(self, session_id: SessionId, segment: TranscriptSegment) -> int: ...

    def last_agent_utterance(self, session_id: SessionId) -> tuple[AgentId, str] | None: ...

    def record_turn_latency(self, session_id: SessionId, record: TurnRecord) -> None: ...

    def add_usage(self, session_id: SessionId, llm_tokens: int, tts_chars: int) -> None: ...


class SpokenPolicy(Protocol):
    """Stress deny-list check on spoken output (AI_AGENTS.md §8). Implemented over
    ``agents.public.AgentsFacade.postprocess_spoken`` by ``application/spoken_policy.py``."""

    regenerate_instruction: str

    def is_blocked(self, agent: AgentId, text: str) -> bool: ...
