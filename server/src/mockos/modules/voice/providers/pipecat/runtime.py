"""``SessionRuntime`` over a Pipecat ``PipelineWorker``: queues RTVI messages and commands
into the running pipeline. Commands are plain Pipecat frames, handled by the processors."""

from __future__ import annotations

from typing import Protocol

from pipecat.frames.frames import Frame, TTSSpeakFrame
from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.frame_processor import FrameDirection
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame
from pipecat.workers.runner import WorkerRunner

from mockos.modules.voice.application.messages import ServerPayload
from mockos.modules.voice.application.ports import RuntimeCommand
from mockos.modules.voice.providers.pipecat.frames import StartIntroFrame


class LastUtterance(Protocol):
    def __call__(self) -> str | None: ...


class PipecatSessionRuntime:
    def __init__(
        self,
        *,
        worker: PipelineWorker,
        last_utterance: LastUtterance,
    ) -> None:
        self._worker = worker
        self._last_utterance = last_utterance
        self._runner = WorkerRunner(handle_sigint=False)

    async def run(self) -> None:
        await self._runner.add_workers(self._worker)
        await self._runner.run(auto_end=False)

    async def queue(self, frame: Frame) -> None:
        """Push a control frame from the start of the pipeline (retries, fallbacks)."""
        await self._worker.queue_frame(frame)

    async def send(self, payload: ServerPayload) -> None:
        # RTVIProcessor sits upstream of the processors, so server messages travel upstream.
        await self._worker.queue_frame(
            RTVIServerMessageFrame(data=payload), FrameDirection.UPSTREAM
        )

    async def command(self, command: RuntimeCommand) -> None:
        if command == "start_intro":
            await self._worker.queue_frame(StartIntroFrame())
            return
        text = self._last_utterance()
        if text:  # replay the last agent line verbatim: no LLM call, same captions
            await self._worker.queue_frame(TTSSpeakFrame(text))

    async def stop(self) -> None:
        await self._worker.end(reason="session ended")
