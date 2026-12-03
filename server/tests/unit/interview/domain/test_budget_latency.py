"""NFR-COST-1 budgets and latency percentile helpers."""

import pytest

from mockos.modules.interview.domain.budget import TurnBudget
from mockos.modules.interview.domain.latency import percentile, speculation_hit_rate


def test_budget_reports_only_the_crossing_call() -> None:
    """NFR-COST-1: exceeding the LLM token or TTS char budget moves the session to CLOSING once."""
    budget = TurnBudget(llm_token_limit=100, tts_char_limit=50)
    assert budget.add(llm_tokens=60) is False
    assert budget.add(llm_tokens=60) is True
    assert budget.exceeded is True
    assert budget.add(llm_tokens=500) is False


def test_budget_tts_limit_triggers_too() -> None:
    """NFR-COST-1: the TTS character budget is enforced independently."""
    budget = TurnBudget(llm_token_limit=10_000, tts_char_limit=50)
    assert budget.add(tts_chars=51) is True


def test_budget_rejects_negative_usage() -> None:
    budget = TurnBudget(llm_token_limit=1, tts_char_limit=1)
    with pytest.raises(ValueError):
        budget.add(llm_tokens=-1)


@pytest.mark.parametrize(
    ("samples", "pct", "expected"),
    [
        ([10, 20, 30, 40], 50, 20.0),
        ([10, 20, 30, 40], 95, 40.0),
        ([5], 95, 5.0),
        ([3, 1, 2], 100, 3.0),
    ],
)
def test_nearest_rank_percentile(samples: list[int], pct: float, expected: float) -> None:
    """NFR-LAT-1: P50/P95 nearest-rank over per-turn latency samples."""
    assert percentile(samples, pct) == expected


def test_percentile_empty_is_none() -> None:
    assert percentile([], 50) is None


def test_speculation_hit_rate() -> None:
    assert speculation_hit_rate(3, 4) == 0.75
    assert speculation_hit_rate(0, 0) is None
