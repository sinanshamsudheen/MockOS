"""In-memory fakes for voice application tests (no Pipecat, no network)."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from mockos.modules.interview.application.public import (
    AgentTurnPlan,
    LiveSession,
    Route,
    SessionAccess,
    TranscriptAppend,
    TurnSignals,
)
from mockos.modules.interview.application.public import (
    TurnLatency as InterviewTurnLatency,
)
from mockos.modules.voice.application.messages import ServerPayload
from mockos.modules.voice.application.ports import (
    IceCandidateIn,
    OfferAnswer,
    OfferRequest,
    PeerConnectedCallback,
    RuntimeCommand,
    RuntimeHooks,
    SessionBinding,
)
from mockos.modules.voice.application.public import IceServerDto
from mockos.shared.types import (
    AgentId,
    Branch,
    EndReason,
    InterviewMode,
    SessionId,
    SessionStatus,
    UserId,
)


class FakeInterview:
    """Structurally satisfies ``InterviewFacade``; records the calls voice makes."""

    def __init__(self, owner: UserId, session_id: SessionId) -> None:
        self.owner = owner
        self.session_id = session_id
        self.attached: list[SessionId] = []
        self.focus: list[tuple[SessionId, bool]] = []
        self.ended: list[tuple[SessionId, EndReason]] = []
        self.connected: list[SessionId] = []
        self.disconnected: list[SessionId] = []

    async def get_session_access(self, session_id: SessionId) -> SessionAccess | None:
        if session_id != self.session_id:
            return None
        return SessionAccess(
            session_id=session_id,
            user_id=self.owner,
            status=SessionStatus.CREATED,
            mode=InterviewMode.FULL_PANEL,
            company_slug=None,
            branch=Branch.CS,
            phase=None,
            session_ms=None,
            created_at=datetime.now(UTC),
            corpus_eligible=False,
        )

    async def attach_pipeline(self, session_id: SessionId, user_id: UserId) -> LiveSession:
        self.attached.append(session_id)
        return LiveSession(
            session_id=session_id,
            user_id=user_id,
            mode=InterviewMode.FULL_PANEL,
            company_slug=None,
            branch=Branch.CS,
            resumed_from_ms=0,
            time_limit_ms=600_000,
        )

    async def end_session(self, session_id: SessionId, reason: EndReason) -> None:
        self.ended.append((session_id, reason))

    async def on_transport_disconnected(self, session_id: SessionId) -> None:
        self.disconnected.append(session_id)

    async def on_transport_connected(self, session_id: SessionId) -> None:
        self.connected.append(session_id)

    def decide_next_speaker(self, session_id: SessionId, signals: TurnSignals) -> Route:
        raise NotImplementedError

    def commit_route(self, session_id: SessionId, route: Route, now_ms: int) -> AgentTurnPlan:
        raise NotImplementedError

    def append_transcript(self, session_id: SessionId, segment: TranscriptAppend) -> int:
        raise NotImplementedError

    def record_barge_in(self, session_id: SessionId, now_ms: int) -> None:
        raise NotImplementedError

    def can_stress_interrupt(
        self, session_id: SessionId, candidate_speaking_ms: int, now_ms: int
    ) -> bool:
        raise NotImplementedError

    def stress_still_warranted(self, session_id: SessionId) -> bool:
        raise NotImplementedError

    def record_stress_deferred(self, session_id: SessionId, now_ms: int) -> None:
        raise NotImplementedError

    def set_editor_focus(self, session_id: SessionId, focused: bool) -> None:
        self.focus.append((session_id, focused))

    def time_left_ms(self, session_id: SessionId, now_ms: int) -> int:
        raise NotImplementedError

    def last_agent_utterance(self, session_id: SessionId) -> tuple[AgentId, str] | None:
        return None

    async def inject_code_result(
        self, session_id: SessionId, submission_id: UUID, summary_block: str
    ) -> None:
        raise NotImplementedError

    async def apply_turn_score(
        self, session_id: SessionId, seq: int, quality: float, comfort: float
    ) -> None:
        raise NotImplementedError

    async def active_session_count(self) -> int:
        return 0

    def add_usage(self, session_id: SessionId, llm_tokens: int, tts_chars: int) -> None:
        raise NotImplementedError

    def record_turn_latency(self, session_id: SessionId, record: InterviewTurnLatency) -> None:
        raise NotImplementedError

    def signal_topic_exhausted(self, session_id: SessionId) -> None:
        raise NotImplementedError


class FakeSignaling:
    """Stands in for SmallWebRTC signaling: a new pc_id triggers the connection callback."""

    def __init__(self) -> None:
        self.offers: list[OfferRequest] = []
        self.ice: list[tuple[str, list[IceCandidateIn]]] = []
        self.ice_servers: list[list[IceServerDto]] = []
        self.released: list[str] = []
        self.closed = False
        self._counter = 0

    async def handle_offer(
        self,
        request: OfferRequest,
        ice_servers: Sequence[IceServerDto],
        on_new_connection: PeerConnectedCallback,
    ) -> OfferAnswer:
        self.offers.append(request)
        self.ice_servers.append(list(ice_servers))
        pc_id = request.pc_id
        if pc_id is None:
            self._counter += 1
            pc_id = f"pc-{self._counter}"
            await on_new_connection(pc_id, object())
        return OfferAnswer(sdp="v=0 answer", type="answer", pc_id=pc_id)

    async def add_ice_candidates(self, pc_id: str, candidates: Sequence[IceCandidateIn]) -> None:
        self.ice.append((pc_id, list(candidates)))

    async def release(self, pc_id: str) -> None:
        self.released.append(pc_id)

    async def close(self) -> None:
        self.closed = True


class FakeRuntime:
    def __init__(self, binding: SessionBinding, hooks: RuntimeHooks) -> None:
        self.binding = binding
        self.hooks = hooks
        self.sent: list[ServerPayload] = []
        self.commands: list[RuntimeCommand] = []
        self.stopped = False
        self._done = asyncio.Event()

    async def run(self) -> None:
        await self._done.wait()

    async def send(self, payload: ServerPayload) -> None:
        self.sent.append(payload)

    async def command(self, command: RuntimeCommand) -> None:
        self.commands.append(command)

    async def stop(self) -> None:
        self.stopped = True
        self._done.set()


class FakeRuntimeFactory:
    def __init__(self) -> None:
        self.runtimes: list[FakeRuntime] = []

    def create(
        self, binding: SessionBinding, connection: object, hooks: RuntimeHooks
    ) -> FakeRuntime:
        runtime = FakeRuntime(binding, hooks)
        self.runtimes.append(runtime)
        return runtime


def offer(pc_id: str | None = None) -> OfferRequest:
    return OfferRequest(sdp="v=0 offer", type="offer", pc_id=pc_id)
