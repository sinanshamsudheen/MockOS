"""Per-session mutable state shared by the voice processors (one pipeline, one task)."""

from __future__ import annotations

from dataclasses import dataclass

from mockos.modules.voice.application.ports import RouteDecision
from mockos.modules.voice.domain.latency import LatencyStats, TurnLatency, summarize
from mockos.shared.types import AgentId


@dataclass
class TurnRouteState:
    loaded_agent: AgentId | None = None
    pending_route: RouteDecision | None = None
    speculating: bool = False
    barge_in: bool = False
    deferred_stress: bool = False


class TurnLatencyRecorder:
    def __init__(self) -> None:
        self._turns: list[TurnLatency] = []
        self.speculation_committed = 0
        self.speculation_discarded = 0
        self.speculation_pending = (
            False  # eager speculation confirmed by EndOfTurn, not yet audible
        )
        self.turn_hit: bool | None = None  # outcome of the speculation for the current turn

    @property
    def turns(self) -> tuple[TurnLatency, ...]:
        return tuple(self._turns)

    def finish_turn(self, turn: TurnLatency) -> None:
        self._turns.append(turn)

    def summary(self) -> LatencyStats:
        return summarize(self._turns)
