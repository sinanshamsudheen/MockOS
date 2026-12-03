"""Builder smoke test (FR-VOICE-1, FR-VOICE-5, NFR-LAT-1): the real Pipecat services and pipeline
are constructed with dummy keys and a mocked SmallWebRTC connection. Nothing connects to the
network. Asserts processor order and the settings taken from SpeechConfig."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from pipecat.pipeline.worker import PipelineWorker
from pipecat.services.cartesia.tts import CartesiaTTSService
from pipecat.services.deepgram.flux.stt import DeepgramFluxSTTService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection

from mockos.modules.interview.application.public import LiveSession
from mockos.modules.voice.application.ports import SessionBinding
from mockos.modules.voice.providers.pipecat.builder import PipecatRuntimeFactory, ProviderKeys
from mockos.modules.voice.providers.pipecat.processors import (
    AgentSwitcher,
    InterruptArbiter,
    SilenceTimer,
    SpeculativeTurnProcessor,
    SpokenGuardrail,
)
from mockos.modules.voice.providers.pipecat.runtime import PipecatSessionRuntime
from mockos.shared.types import Branch, InterviewMode, new_id

from .processor_fakes import SPEECH, RecordingTurns


class _Policy:
    regenerate_instruction = "stricter"

    def is_blocked(self, agent: Any, text: str) -> bool:
        return False


class _Hooks:
    async def on_client_command(self, session_id: Any, command: Any) -> None:
        return None

    async def on_transport_connected(self, session_id: Any) -> None:
        return None

    async def on_transport_disconnected(self, session_id: Any) -> None:
        return None


def _binding() -> SessionBinding:
    session_id = new_id()
    user_id = new_id()
    live = LiveSession(
        session_id=session_id,
        user_id=user_id,
        mode=InterviewMode.FULL_PANEL,
        company_slug=None,
        branch=Branch.CS,
        resumed_from_ms=0,
        time_limit_ms=600_000,
    )
    return SessionBinding(session_id=session_id, user_id=user_id, live=live, speech=SPEECH)


def _steps(worker: PipelineWorker) -> list[Any]:
    """Pipecat wraps the built pipeline as [source, pipeline, sink]; the steps are one level in."""
    inner = worker.pipeline.processors[1]
    return list(inner.processors)


def _runtime() -> tuple[PipecatSessionRuntime, Any]:
    binding = _binding()
    turns = RecordingTurns(owner=binding.user_id, session_id=binding.session_id)
    keys = ProviderKeys(
        deepgram_api_key="dg-test",
        cartesia_api_key="ca-test",
        openai_api_key="sk-test",
        initial_voice_id="voice-hr",
    )
    factory = PipecatRuntimeFactory(keys=keys, turns=turns, policy=_Policy())
    connection = MagicMock(spec=SmallWebRTCConnection)
    runtime = factory.create(binding, connection, _Hooks())
    assert isinstance(runtime, PipecatSessionRuntime)
    return runtime, runtime._worker  # type: ignore[attr-defined]


async def test_builder_assembles_processors_in_the_documented_order() -> None:
    """VOICE_PIPELINE §1: STT -> RTVI -> arbiter -> speculation -> silence -> switcher -> user
    aggregator -> LLM -> guardrail -> TTS -> transport output -> assistant aggregator."""
    _, worker = _runtime()
    names = [type(p).__name__ for p in _steps(worker)]
    order = [
        "SmallWebRTCInputTransport",
        "DeepgramFluxSTTService",
        "RTVIProcessor",
        InterruptArbiter.__name__,
        SpeculativeTurnProcessor.__name__,
        SilenceTimer.__name__,
        AgentSwitcher.__name__,
        "LLMUserAggregator",
        OpenAILLMService.__name__,
        SpokenGuardrail.__name__,
        CartesiaTTSService.__name__,
        "SmallWebRTCOutputTransport",
        "LLMAssistantAggregator",
    ]
    positions = [names.index(n) for n in order]
    assert positions == sorted(positions), names


async def test_stt_is_flux_with_eager_eot_and_mip_opt_out() -> None:
    """VOICE_PIPELINE §2 / §11: mip_opt_out=True, eager end-of-turn on, thresholds from Settings."""
    _, worker = _runtime()
    stt = next(p for p in _steps(worker) if isinstance(p, DeepgramFluxSTTService))
    assert stt._mip_opt_out is True
    assert stt.eager_end_of_turn_enabled is True
    assert stt._settings.model == SPEECH.flux_model
    assert stt._settings.eager_eot_threshold == SPEECH.eager_eot_threshold
    assert stt._settings.eot_threshold == SPEECH.eot_threshold
    assert list(stt._settings.keyterm) == list(SPEECH.keyterms)


async def test_tts_and_llm_take_model_and_opening_voice_from_config() -> None:
    """FR-VOICE-5 / no hardcoded model names: models and the opening voice come from config."""
    _, worker = _runtime()
    tts = next(p for p in _steps(worker) if isinstance(p, CartesiaTTSService))
    llm = next(p for p in _steps(worker) if isinstance(p, OpenAILLMService))
    assert tts._settings.voice == "voice-hr"
    assert tts._settings.model == SPEECH.tts_model
    assert llm._settings.model == SPEECH.llm_model


async def test_runtime_queues_frames_without_connecting() -> None:
    """The smoke test never runs the pipeline: no network, no start frame."""
    runtime, worker = _runtime()
    assert runtime._worker is worker
    assert not worker.has_finished()
