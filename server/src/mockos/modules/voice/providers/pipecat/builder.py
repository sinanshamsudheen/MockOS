"""Concrete session pipeline: Deepgram Flux -> RTVI -> processors -> OpenAI -> Cartesia ->
SmallWebRTC (VOICE_PIPELINE.md §1, Pipecat 1.17 per §11). Built per session from ports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from pipecat.frames.frames import ErrorFrame, Frame, LLMMessagesAppendFrame
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.processors.frameworks.rtvi import RTVIObserver, RTVIProcessor
from pipecat.processors.frameworks.rtvi.models import ClientMessage as RTVIClientMessage
from pipecat.services.cartesia.tts import CartesiaTTSService
from pipecat.services.deepgram.flux.stt import DeepgramFluxSTTService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

from mockos.modules.voice.application.messages import ServerPayload, notice_payload
from mockos.modules.voice.application.ports import (
    ClientCommand,
    ClientCommandKind,
    RuntimeHooks,
    SessionBinding,
    SessionRuntime,
    SessionRuntimeFactory,
    SpokenPolicy,
    TurnRouter,
)
from mockos.modules.voice.providers.pipecat.degradation import DegradationHandler, ServiceWatchdog
from mockos.modules.voice.providers.pipecat.processors import (
    AgentSwitcher,
    InterruptArbiter,
    SilenceTimer,
    SpeculationMatchPolicy,
    SpeculativeTurnProcessor,
    SpokenGuardrail,
    TranscriptObserver,
    TurnLatencyObserver,
)
from mockos.modules.voice.providers.pipecat.processors.observers import UsageObserver
from mockos.modules.voice.providers.pipecat.route_state import TurnLatencyRecorder, TurnRouteState
from mockos.modules.voice.providers.pipecat.runtime import PipecatSessionRuntime
from mockos.shared.clock import SessionClock
from mockos.shared.types import SessionId

_CLIENT_KINDS: frozenset[str] = frozenset(
    {"client.ready", "editor.focus", "candidate.request_repeat", "candidate.end_session"}
)


@dataclass(frozen=True)
class ProviderKeys:
    """Third-party credentials and the opening voice. Built in bootstrap from ``Settings``."""

    deepgram_api_key: str
    cartesia_api_key: str
    openai_api_key: str
    initial_voice_id: str


def client_command_from_rtvi(kind: str, data: object) -> ClientCommand | None:
    """Map an RTVI client message (``t``/``d``, API.md §4.1) to an application command."""
    if kind not in _CLIENT_KINDS:
        return None
    focused = data.get("focused") if isinstance(data, dict) else None
    return ClientCommand(
        kind=cast("ClientCommandKind", kind),
        focused=focused if isinstance(focused, bool) else None,
    )


class _Late:
    """Late binding: callbacks given to processors exist before the runtime does."""

    def __init__(self) -> None:
        self.runtime: PipecatSessionRuntime | None = None

    async def queue(self, frame: Frame) -> None:
        if self.runtime is not None:
            await self.runtime.queue(frame)

    async def send(self, payload: ServerPayload) -> None:
        if self.runtime is not None:
            await self.runtime.send(payload)


class _SttErrorObserver(BaseObserver):
    """Flux errors -> ``stt_reconnecting``; an unusable processor -> ``stt_unavailable``
    (ARCHITECTURE.md §6). Pipecat's websocket layer owns the bounded reconnect."""

    def __init__(self, late: _Late) -> None:
        super().__init__()
        self._late = late

    async def on_push_frame(self, data: FramePushed) -> None:
        if not (data.first_push and isinstance(data.frame, ErrorFrame)):
            return
        if not isinstance(data.source, DeepgramFluxSTTService):
            return
        if data.source.is_usable:
            await self._late.send(
                notice_payload("warning", "stt_reconnecting", "Speech recognition is reconnecting.")
            )
        else:
            await self._late.send(
                notice_payload("error", "stt_unavailable", "Speech recognition is unavailable.")
            )


class PipecatRuntimeFactory(SessionRuntimeFactory):
    def __init__(self, *, keys: ProviderKeys, turns: TurnRouter, policy: SpokenPolicy) -> None:
        self._keys = keys
        self._turns = turns
        self._policy = policy

    def create(
        self, binding: SessionBinding, connection: object, hooks: RuntimeHooks
    ) -> SessionRuntime:
        speech = binding.speech
        session_id = binding.session_id
        turns = self._turns
        clock = SessionClock(offset_ms=binding.live.resumed_from_ms)
        route_state = TurnRouteState()
        recorder = TurnLatencyRecorder()
        late = _Late()

        stt = DeepgramFluxSTTService(
            api_key=self._keys.deepgram_api_key,
            mip_opt_out=True,
            should_interrupt=True,
            enable_eager_end_of_turn=True,
            eager_match_policy=SpeculationMatchPolicy(
                fillers=speech.fillers, max_filler_append=speech.speculation_max_filler_append
            ),
            settings=DeepgramFluxSTTService.Settings(
                model=speech.flux_model,
                eager_eot_threshold=speech.eager_eot_threshold,
                eot_threshold=speech.eot_threshold,
                eot_timeout_ms=speech.eot_timeout_ms,
                keyterm=list(speech.keyterms),
            ),
        )
        tts = CartesiaTTSService(
            api_key=self._keys.cartesia_api_key,
            settings=CartesiaTTSService.Settings(
                model=speech.tts_model, voice=self._keys.initial_voice_id
            ),
        )
        llm = OpenAILLMService(
            api_key=self._keys.openai_api_key,
            settings=OpenAILLMService.Settings(model=speech.llm_model),
        )
        rtvi = RTVIProcessor()
        pair = LLMContextAggregatorPair(LLMContext())
        transport = SmallWebRTCTransport(
            webrtc_connection=_as_connection(connection),
            params=TransportParams(audio_in_enabled=True, audio_out_enabled=True),
        )

        pipeline = Pipeline(
            [
                transport.input(),
                stt,
                rtvi,
                InterruptArbiter(
                    turns=turns, session_id=session_id, clock=clock, route_state=route_state
                ),
                SpeculativeTurnProcessor(
                    turns=turns,
                    session_id=session_id,
                    clock=clock,
                    speech=speech,
                    route_state=route_state,
                    recorder=recorder,
                ),
                SilenceTimer(speech=speech, clock=clock),
                AgentSwitcher(
                    turns=turns,
                    session_id=session_id,
                    clock=clock,
                    speech=speech,
                    route_state=route_state,
                    recorder=recorder,
                ),
                pair.user(),
                llm,
                SpokenGuardrail(
                    speech=speech,
                    route_state=route_state,
                    policy=self._policy,
                    regenerate=lambda instruction: late.queue(_regenerate(instruction)),
                ),
                tts,
                transport.output(),
                pair.assistant(),
            ]
        )
        handler = DegradationHandler(
            downstream=late,
            loaded_agent=lambda: route_state.loaded_agent,
            now_ms=clock.now_ms,
            backoff_s=speech.llm_retry_backoff_s,
            retry_after_cap_s=speech.llm_retry_after_cap_s,
        )
        worker = PipelineWorker(
            pipeline,
            params=PipelineParams(
                audio_in_sample_rate=speech.audio_in_sample_rate,
                enable_metrics=True,
                enable_usage_metrics=True,
            ),
            observers=[
                RTVIObserver(rtvi),
                TurnLatencyObserver(
                    clock=clock,
                    recorder=recorder,
                    route_state=route_state,
                    turns=turns,
                    session_id=session_id,
                ),
                TranscriptObserver(
                    turns=turns, session_id=session_id, clock=clock, route_state=route_state
                ),
                UsageObserver(turns=turns, session_id=session_id),
                ServiceWatchdog(
                    first_byte_timeout_s=speech.tts_first_byte_timeout_s, handler=handler
                ),
                _SttErrorObserver(late),
            ],
            rtvi_processor=rtvi,
        )
        runtime = PipecatSessionRuntime(
            worker=worker,
            last_utterance=lambda: _last_text(turns, session_id),
        )
        late.runtime = runtime

        @transport.event_handler("on_client_connected")
        async def _connected(_transport: object, _conn: object) -> None:
            await hooks.on_transport_connected(session_id)

        @transport.event_handler("on_client_disconnected")
        async def _disconnected(_transport: object, _conn: object) -> None:
            await hooks.on_transport_disconnected(session_id)

        @rtvi.event_handler("on_client_message")
        async def _client_message(_rtvi: object, message: RTVIClientMessage) -> None:
            command = client_command_from_rtvi(message.type, message.data)
            if command is not None:
                await hooks.on_client_command(session_id, command)

        return runtime


def _regenerate(instruction: str) -> Frame:
    return LLMMessagesAppendFrame(
        messages=[{"role": "developer", "content": instruction}], run_llm=True
    )


def _last_text(turns: TurnRouter, session_id: SessionId) -> str | None:
    last = turns.last_agent_utterance(session_id)
    return None if last is None else last[1]


def _as_connection(connection: object) -> SmallWebRTCConnection:
    if not isinstance(connection, SmallWebRTCConnection):
        raise TypeError("expected a SmallWebRTCConnection")
    return connection
