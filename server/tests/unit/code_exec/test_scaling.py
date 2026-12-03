"""FR-CODE-4: observed scaling buckets from log-log slope of median timings."""

import pytest

from mockos.modules.code_exec.domain.models import ScaleBucket
from mockos.modules.code_exec.domain.scaling import classify, fit_scaling


def _series(exponent: float, base_ms: float = 1.0) -> dict[int, list[float]]:
    """Timings t = base * n**exponent for n = 10^1, 10^2, 10^3 (three repeats each)."""
    return {k: [base_ms * (10**k) ** exponent] * 3 for k in (1, 2, 3)}


@pytest.mark.parametrize(
    ("exponent", "bucket"),
    [
        (1.0, ScaleBucket.LINEAR),
        (1.2, ScaleBucket.LINEAR),
        (1.5, ScaleBucket.N_LOG_N),
        (1.7, ScaleBucket.N_LOG_N),
        (2.0, ScaleBucket.QUADRATIC),
        (3.0, ScaleBucket.QUADRATIC),
    ],
)
def test_fit_buckets(exponent: float, bucket: ScaleBucket) -> None:
    """FR-CODE-4: <1.3 linear-ish, 1.3..1.7 n log n-ish, >1.7 quadratic or worse."""
    fit = fit_scaling(_series(exponent))
    assert fit.bucket is bucket
    assert fit.slope is not None
    assert abs(fit.slope - exponent) < 1e-9
    assert fit.lower_bound is False


def test_classify_boundaries() -> None:
    assert classify(1.29, linear_max=1.3, nlogn_max=1.7) is ScaleBucket.LINEAR
    assert classify(1.3, linear_max=1.3, nlogn_max=1.7) is ScaleBucket.N_LOG_N
    assert classify(1.7, linear_max=1.3, nlogn_max=1.7) is ScaleBucket.N_LOG_N
    assert classify(1.71, linear_max=1.3, nlogn_max=1.7) is ScaleBucket.QUADRATIC


def test_median_of_repeats_resists_one_outlier() -> None:
    """FR-CODE-4: scale tests run 3 times and the median is used."""
    samples = {1: [1.0, 1000.0, 1.0], 2: [100.0, 100.0, 100.0], 3: [10000.0, 10000.0, 10000.0]}
    fit = fit_scaling(samples)
    assert [p.time_ms for p in fit.points] == [1.0, 100.0, 10000.0]
    assert fit.bucket is ScaleBucket.QUADRATIC


def test_quadratic_shape_on_seed_sizes_is_detected() -> None:
    """Regression: a quadratic solver measured on n = 1e2, 1e3, 1e4 must not look linear."""
    fit = fit_scaling({2: [4.0] * 3, 3: [400.0] * 3, 4: [40_000.0] * 3})
    assert fit.bucket is ScaleBucket.QUADRATIC


def test_timeout_is_a_lower_bound_point_and_marks_the_fit() -> None:
    """A timed-out size stays in the fit at the timeout value; the result is a lower bound."""
    fit = fit_scaling(
        {2: [4.0] * 3, 3: [380.0] * 3, 4: [3000.0] * 3},
        timed_out=frozenset({4}),
    )
    assert fit.points[-1].timed_out is True
    assert fit.points[-1].time_ms == 3000.0
    assert fit.lower_bound is True


def test_largest_size_timeout_without_quadratic_fit_gives_no_bucket() -> None:
    """If the largest size timed out and the fit is not quadratic, the shape is unknown."""
    fit = fit_scaling({2: [10.0] * 3, 3: [11.0] * 3, 4: [3000.0] * 3}, timed_out=frozenset({4}))
    assert fit.bucket is None
    assert fit.slope is not None


def test_insufficient_points_yield_no_bucket() -> None:
    fit = fit_scaling({3: [5.0, 5.0, 5.0]})
    assert fit.bucket is None
    assert fit.slope is None
