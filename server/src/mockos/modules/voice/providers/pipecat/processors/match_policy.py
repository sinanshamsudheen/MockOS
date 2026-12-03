"""Eager-to-final transcript match for Pipecat's speculation gate (VOICE_PIPELINE.md §3)."""

from __future__ import annotations

from collections.abc import Collection

from pipecat.turns.user_stop import EagerMatchPolicy

from mockos.modules.voice.domain.commit_rule import can_commit_speculation


class SpeculationMatchPolicy(EagerMatchPolicy):
    def __init__(self, *, fillers: Collection[str], max_filler_append: int) -> None:
        self._fillers = frozenset(fillers)
        self._max_filler_append = max_filler_append

    def matches(self, eager: str, final: str) -> bool:
        return can_commit_speculation(
            eager, final, fillers=self._fillers, max_filler_append=self._max_filler_append
        )
