"""Latency aggregation helpers (ARCHITECTURE.md §7, NFR-LAT-1/2)."""

from __future__ import annotations

import math
from collections.abc import Sequence


def percentile(samples: Sequence[int], pct: float) -> float | None:
    """Nearest-rank percentile. ``None`` for an empty sample set."""
    if not samples:
        return None
    if not 0 < pct <= 100:
        raise ValueError("pct must be in (0, 100]")
    ordered = sorted(samples)
    rank = math.ceil(pct / 100 * len(ordered))
    return float(ordered[max(rank, 1) - 1])


def speculation_hit_rate(hits: int, attempts: int) -> float | None:
    return None if attempts == 0 else hits / attempts
