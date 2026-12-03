"""Spoken-output guardrails between the LLM and TTS (AI_AGENTS.md §8).

Strips handoff tags (which may span chunks), markdown markers and list bullets, and caps the
spoken word count per response. Text is held back only while a tag could still be forming.
The stress deny-list is checked on the accumulated reply after each chunk: on a hit the reply
is interrupted and regenerated once with a stricter instruction; a second hit drops it silently.
Tag and word state resets on every LLMFullResponseStartFrame.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import replace

from pipecat.frames.frames import (
    Frame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from mockos.modules.voice.application.ports import SpeechConfig, SpokenPolicy
from mockos.modules.voice.providers.pipecat.route_state import TurnRouteState
from mockos.shared.types import AgentId

_OPEN = "<handoff"
_CLOSE = "</handoff>"
_MARKDOWN = re.compile(r"[*#`]+|^\s*[-+]\s+", re.MULTILINE)

Regenerate = Callable[[str], Awaitable[None]]


def _partial_suffix(text: str, token: str) -> str:
    """Longest suffix of ``text`` that is a proper prefix of ``token``."""
    for k in range(min(len(token) - 1, len(text)), 0, -1):
        if text.endswith(token[:k]):
            return text[-k:]
    return ""


class SpokenGuardrail(FrameProcessor):
    def __init__(
        self,
        *,
        speech: SpeechConfig,
        route_state: TurnRouteState,
        policy: SpokenPolicy,
        regenerate: Regenerate,
    ) -> None:
        super().__init__()
        self._max_words = speech.spoken_max_words
        self._state = route_state
        self._policy = policy
        self._regenerate = regenerate
        self._retried = False  # one regeneration per candidate turn
        self._reset()

    def _reset(self) -> None:
        self._pending = ""
        self._suppress = False
        self._words = 0
        self._raw = ""
        self._dropping = False
        self._blocked = False

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMFullResponseStartFrame):
            self._reset()
        elif isinstance(frame, LLMTextFrame):
            if self._dropping:
                return
            self._raw += frame.text
            if self._policy.is_blocked(self._state.loaded_agent or AgentId.TECHNICAL, self._raw):
                await self._on_blocked()
                return
            text = self._transform(frame.text, final=False)
            if not text:
                return
            await self.push_frame(replace(frame, text=text), direction)
            return
        elif isinstance(frame, LLMFullResponseEndFrame):
            if not self._dropping:
                tail = self._transform("", final=True)
                if tail:
                    await self.push_frame(LLMTextFrame(text=tail), direction)
            if not self._blocked:
                self._retried = False
            self._reset()
        await self.push_frame(frame, direction)

    async def _on_blocked(self) -> None:
        self._dropping = True
        self._blocked = True
        await self.broadcast_interruption()
        if not self._retried:
            self._retried = True
            await self._regenerate(self._policy.regenerate_instruction)

    def _transform(self, chunk: str, *, final: bool) -> str:
        """Remove handoff markup (possibly split across chunks), markdown, and cap words."""
        buf = self._pending + chunk
        self._pending = ""
        out: list[str] = []
        while buf:
            if self._suppress:
                idx = buf.find(_CLOSE)
                if idx == -1:
                    if not final:
                        self._pending = _partial_suffix(buf, _CLOSE)
                    buf = ""
                    break
                buf = buf[idx + len(_CLOSE) :]
                self._suppress = False
                continue
            idx = buf.find(_OPEN)
            if idx == -1:
                if final:
                    out.append(buf)
                else:
                    hold = _partial_suffix(buf, _OPEN)
                    out.append(buf[: len(buf) - len(hold)])
                    self._pending = hold
                buf = ""
                break
            out.append(buf[:idx])
            buf = buf[idx:]
            self._suppress = True
        text = _MARKDOWN.sub("", "".join(out))
        return self._cap(text)

    def _cap(self, text: str) -> str:
        kept: list[str] = []
        for piece in re.split(r"(\s+)", text):
            if not piece:
                continue
            if piece.isspace():
                kept.append(piece)
                continue
            if self._words >= self._max_words:
                break
            self._words += 1
            kept.append(piece)
        return "".join(kept)
