"""Per-turn latency records and session aggregates (ARCHITECTURE.md §7, NFR-LAT-1/2/4).

``eot_ms`` is the Flux EndOfTurn time and ``audio_out_ms`` the first agent audio byte leaving
the server, both on the session clock. Percentiles use nearest-rank.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict


class TurnLatency(BaseModel):
    model_config = ConfigDict(frozen=True)

    turn_id: int
    eager_eot_ms: int | None = None
    eot_ms: int | None = None
    llm_first_token_ms: int | None = None
    tts_first_byte_ms: int | None = None
    audio_out_ms: int | None = None
    speculation_hit: bool | None = None

    @property
    def eot_to_audio_ms(self) -> int | None:
        if self.eot_ms is None or self.audio_out_ms is None:
            return None
        return self.audio_out_ms - self.eot_ms


class LatencyStats(BaseModel):
    model_config = ConfigDict(frozen=True)

    count: int
    p50_ms: float | None
    p95_ms: float | None
    speculation_hit_rate: float | None


def percentile(values: Sequence[float], pct: float) -> float | None:
    """Nearest-rank percentile; ``None`` for an empty sequence."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def summarize(turns: Sequence[TurnLatency]) -> LatencyStats:
    durations = [d for t in turns if (d := t.eot_to_audio_ms) is not None]
    judged = [t.speculation_hit for t in turns if t.speculation_hit is not None]
    hit_rate = sum(judged) / len(judged) if judged else None
    return LatencyStats(
        count=len(durations),
        p50_ms=percentile(durations, 50),
        p95_ms=percentile(durations, 95),
        speculation_hit_rate=hit_rate,
    )
