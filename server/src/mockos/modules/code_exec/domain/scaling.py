"""Scaling fit: log-log slope over median timings (CODE_EXECUTION.md §4). Pure.

Timeouts are kept as points at the run-timeout value. Their true time is larger, so a fit that
includes them is a lower bound. When the largest size timed out and the fit is not quadratic
there is no bucket, because the observation cannot distinguish the shapes.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence

from mockos.modules.code_exec.domain.models import ScaleBucket, ScalePoint, ScalingFit

#: Timings below this are clamped so log() stays finite (ms).
MIN_TIME_MS = 0.1


def classify(slope: float, *, linear_max: float, nlogn_max: float) -> ScaleBucket:
    if slope < linear_max:
        return ScaleBucket.LINEAR
    if slope <= nlogn_max:
        return ScaleBucket.N_LOG_N
    return ScaleBucket.QUADRATIC


def fit_scaling(
    samples: Mapping[int, Sequence[float]],
    *,
    timed_out: frozenset[int] = frozenset(),
    linear_max: float = 1.3,
    nlogn_max: float = 1.7,
) -> ScalingFit:
    """``samples[k]`` holds the repeat timings (ms) for n = 10^k. ``timed_out`` lists the sizes
    where a repeat hit the run timeout; their values must be the timeout itself."""
    points = [
        ScalePoint(
            size_class=k,
            time_ms=statistics.median(samples[k]),
            timed_out=k in timed_out,
        )
        for k in sorted(samples)
        if samples[k]
    ]
    lower_bound = any(p.timed_out for p in points)
    if len(points) < 2:
        return ScalingFit(slope=None, bucket=None, points=tuple(points), lower_bound=lower_bound)

    xs = [p.size_class * math.log(10) for p in points]
    ys = [math.log(max(p.time_ms, MIN_TIME_MS)) for p in points]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    var_x = sum((x - mean_x) ** 2 for x in xs)
    if var_x == 0:
        return ScalingFit(slope=None, bucket=None, points=tuple(points), lower_bound=lower_bound)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / var_x

    bucket: ScaleBucket | None = classify(slope, linear_max=linear_max, nlogn_max=nlogn_max)
    if points[-1].timed_out and bucket is not ScaleBucket.QUADRATIC:
        bucket = None  # largest size timed out: only a quadratic-or-worse claim survives
    return ScalingFit(
        slope=slope,
        bucket=bucket,
        points=tuple(points),
        lower_bound=lower_bound,
    )
