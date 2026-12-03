"""Builds one session's pipeline runtime from ports (VOICE_PIPELINE.md §1).

The Pipecat assembly itself (STT -> RTVI -> arbiter -> speculation -> aggregator -> switcher ->
LLM -> TTS -> transport) lives in ``providers/pipecat``; this factory validates the binding and
hands it over, so the application layer stays testable without Pipecat.
"""

from __future__ import annotations

from mockos.modules.voice.application.ports import (
    RuntimeHooks,
    SessionBinding,
    SessionRuntime,
    SessionRuntimeFactory,
)


class PipelineFactory:
    def __init__(self, runtimes: SessionRuntimeFactory) -> None:
        self._runtimes = runtimes

    def build(
        self, binding: SessionBinding, connection: object, hooks: RuntimeHooks
    ) -> SessionRuntime:
        if binding.live.session_id != binding.session_id or binding.live.user_id != binding.user_id:
            raise ValueError("session binding does not match the live session")
        return self._runtimes.create(binding, connection, hooks)
