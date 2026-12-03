"""VoiceService: implements ``VoiceFacade`` and serves the two voice API use cases.

Ownership: every session-scoped call checks the owner here (404 for another user's session),
before any pipeline or signaling work. Event handlers are subscribed in ``bootstrap.py``.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from mockos.modules.interview.application.public import InterviewFacade
from mockos.modules.voice.application.messages import (
    ServerPayload,
    code_open,
    code_result,
    metrics_update,
    phase_change,
    session_ending,
    session_notice,
)
from mockos.modules.voice.application.pipeline_factory import PipelineFactory
from mockos.modules.voice.application.ports import (
    ClientCommand,
    IceCandidatesRequest,
    OfferAnswer,
    OfferRequest,
    SessionBinding,
    SessionRuntime,
    SignalingPort,
    SpeechConfig,
)
from mockos.modules.voice.application.public import IceServerDto
from mockos.modules.voice.application.registry import ActivePipeline, SessionPipelines
from mockos.modules.voice.application.turn import TurnConfig, mint_ice_servers
from mockos.shared.errors import ConflictError, NotFoundError
from mockos.shared.events import (
    CodeEvaluated,
    CodeProblemOpened,
    NoticeRaised,
    PhaseChanged,
    SessionEnded,
    SessionEnding,
    SessionInterrupted,
    TurnScored,
)
from mockos.shared.tasks import fire_and_forget
from mockos.shared.types import EndReason, SessionId, UserId

logger = logging.getLogger(__name__)


class VoiceService:
    def __init__(
        self,
        *,
        interview: InterviewFacade,
        signaling: SignalingPort,
        pipeline_factory: PipelineFactory,
        speech: SpeechConfig,
        turn: TurnConfig,
        pipelines: SessionPipelines | None = None,
        now_unix: Callable[[], float] = time.time,
    ) -> None:
        self._interview = interview
        self._signaling = signaling
        self._factory = pipeline_factory
        self._speech = speech
        self._turn = turn
        self._pipelines = pipelines or SessionPipelines()
        self._now_unix = now_unix

    # --- VoiceFacade --------------------------------------------------------------

    def mint_ice_servers(self, session_id: SessionId) -> list[IceServerDto]:
        return mint_ice_servers(self._turn, session_id, int(self._now_unix()))

    def active_pipelines(self) -> int:
        return len(self._pipelines)

    # --- API use cases -------------------------------------------------------------

    async def create_offer(
        self, user_id: UserId, session_id: SessionId, offer: OfferRequest
    ) -> OfferAnswer:
        known = self._pipelines.by_pc(offer.pc_id) if offer.pc_id else None
        if known is not None:
            self._assert_owner(known, session_id, user_id)
            return await self._signaling.handle_offer(
                offer, self.mint_ice_servers(session_id), self._ignore_new_connection
            )

        access = await self._interview.get_session_access(session_id)
        if access is None or access.user_id != user_id:
            raise NotFoundError("session not found")
        if self._pipelines.get(session_id) is not None:
            raise ConflictError("session already has a live pipeline")
        live = await self._interview.attach_pipeline(session_id, user_id)
        binding = SessionBinding(
            session_id=session_id, user_id=user_id, live=live, speech=self._speech
        )

        async def start_pipeline(pc_id: str, connection: object) -> None:
            runtime = self._factory.build(binding, connection, self)
            active = ActivePipeline(
                session_id=session_id, user_id=user_id, pc_id=pc_id, runtime=runtime
            )
            self._pipelines.add(active)
            task = fire_and_forget(runtime.run(), name=f"voice-pipeline:{session_id}")
            active.task = task
            task.add_done_callback(lambda _: self._on_pipeline_finished(session_id, runtime, pc_id))

        return await self._signaling.handle_offer(
            offer, self.mint_ice_servers(session_id), start_pipeline
        )

    async def add_ice_candidates(
        self, user_id: UserId, session_id: SessionId, request: IceCandidatesRequest
    ) -> None:
        active = self._pipelines.by_pc(request.pc_id)
        if active is None:
            raise NotFoundError("connection not found")
        self._assert_owner(active, session_id, user_id)
        await self._signaling.add_ice_candidates(request.pc_id, request.candidates)

    async def close(self) -> None:
        for active in self._pipelines.all():
            await active.runtime.stop()
            await self._signaling.release(active.pc_id)
        await self._signaling.close()

    # --- RuntimeHooks (called by a running pipeline) ----------------------------------

    async def on_client_command(self, session_id: SessionId, command: ClientCommand) -> None:
        active = self._pipelines.get(session_id)
        if active is None:
            return
        if command.kind == "client.ready":
            await active.runtime.command("start_intro")
        elif command.kind == "editor.focus":
            self._interview.set_editor_focus(session_id, bool(command.focused))
        elif command.kind == "candidate.request_repeat":
            await active.runtime.command("repeat_last")
        else:
            await self._interview.end_session(session_id, EndReason.USER)

    async def on_transport_connected(self, session_id: SessionId) -> None:
        await self._interview.on_transport_connected(session_id)

    async def on_transport_disconnected(self, session_id: SessionId) -> None:
        await self._interview.on_transport_disconnected(session_id)

    # --- bus handlers (subscribed in bootstrap.py) -----------------------------------

    async def on_phase_changed(self, event: PhaseChanged) -> None:
        await self._send(event.session_id, phase_change(event))

    async def on_turn_scored(self, event: TurnScored) -> None:
        await self._send(event.session_id, metrics_update(event))

    async def on_code_problem_opened(self, event: CodeProblemOpened) -> None:
        await self._send(event.session_id, code_open(event))

    async def on_code_evaluated(self, event: CodeEvaluated) -> None:
        await self._send(event.session_id, code_result(event))

    async def on_notice_raised(self, event: NoticeRaised) -> None:
        await self._send(event.session_id, session_notice(event))

    async def on_session_ending(self, event: SessionEnding) -> None:
        await self._send(event.session_id, session_ending(event))

    async def on_session_ended(self, event: SessionEnded) -> None:
        await self._drop_pipeline(event.session_id)

    async def on_session_interrupted(self, event: SessionInterrupted) -> None:
        # Interrupted sessions can be resumed; the old pipeline must go so a new offer can attach.
        await self._drop_pipeline(event.session_id)

    async def _drop_pipeline(self, session_id: SessionId) -> None:
        active = self._pipelines.remove(session_id)
        if active is not None:
            await active.runtime.stop()
            await self._signaling.release(active.pc_id)

    # --- helpers -------------------------------------------------------------------

    @staticmethod
    def _assert_owner(active: ActivePipeline, session_id: SessionId, user_id: UserId) -> None:
        if active.session_id != session_id or active.user_id != user_id:
            raise NotFoundError("session not found")

    async def _send(self, session_id: SessionId, payload: ServerPayload) -> None:
        active = self._pipelines.get(session_id)
        if active is None:
            return
        await active.runtime.send(payload)

    def _on_pipeline_finished(
        self, session_id: SessionId, runtime: SessionRuntime, pc_id: str
    ) -> None:
        self._pipelines.discard_runtime(session_id, runtime)
        fire_and_forget(self._signaling.release(pc_id), name=f"voice-release:{pc_id}")

    async def _ignore_new_connection(self, pc_id: str, connection: object) -> None:
        logger.info("renegotiated connection %s without a new pipeline", pc_id)
