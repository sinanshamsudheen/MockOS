"""RTVI server messages travel UPSTREAM: the RTVIProcessor sits upstream of the voice processors."""

from __future__ import annotations

from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame

from mockos.modules.voice.application.messages import ServerPayload


async def send_to_client(processor: FrameProcessor, payload: ServerPayload) -> None:
    await processor.push_frame(RTVIServerMessageFrame(data=payload), FrameDirection.UPSTREAM)
