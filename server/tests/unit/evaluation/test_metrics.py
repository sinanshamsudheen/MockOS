"""metrics.py: filler spans, speech stats, acoustic confidence, technical accuracy."""

from __future__ import annotations

import pytest

from mockos.modules.evaluation.domain.metrics import (
    PhraseSpan,
    acoustic_confidence,
    combine,
    count_phrases,
    filler_counts,
    match_phrases,
    speech_stats,
    technical_accuracy_pct,
)
from mockos.modules.evaluation.domain.models import EvaluationTuning, WordTiming

TUNING = EvaluationTuning()


def _n(count: int) -> list[str]:
    """Distinct words so that repeated-word hesitations do not interfere."""
    return [f"w{i}" for i in range(count)]


def _seq(words: list[str], dur_ms: int = 500, gap_ms: int = 0, start: int = 0) -> list[WordTiming]:
    out: list[WordTiming] = []
    t = start
    for w in words:
        out.append(WordTiming(word=w, start_ms=t, end_ms=t + dur_ms, confidence=0.9))
        t += dur_ms + gap_ms
    return out


# --- filler detection ---------------------------------------------------------------------


def test_single_word_filler_detected_case_insensitively() -> None:
    """FR-XRAY-2: filler-word count (inline highlight spans)."""
    text = "Um, I think it is UM fine"
    spans = match_phrases(text, TUNING.filler_phrases)
    assert [s.phrase for s in spans] == ["um", "um"]
    assert text[spans[0].start : spans[0].end] == "Um"
    assert text[spans[1].start : spans[1].end] == "UM"


def test_hinglish_matlab_is_a_filler() -> None:
    """FR-XRAY-2: Hinglish fillers from the configurable list."""
    text = "matlab the complexity is, matlab, log n"
    spans = match_phrases(text, TUNING.filler_phrases)
    assert [s.phrase for s in spans] == ["matlab", "matlab"]


def test_basically_and_actually_are_fillers() -> None:
    text = "basically it is actually O(n)"
    counts = filler_counts(match_phrases(text, TUNING.filler_phrases))
    assert {c.phrase: c.count for c in counts} == {"basically": 1, "actually": 1}


def test_multi_word_filler_matched_as_one_span() -> None:
    text = "it is, you   know, kind of fast"
    spans = match_phrases(text, TUNING.filler_phrases)
    assert [s.phrase for s in spans] == ["you know", "kind of"]
    assert text[spans[0].start : spans[0].end] == "you   know"
    assert text[spans[1].start : spans[1].end] == "kind of"


def test_longest_phrase_wins_over_its_prefix_word() -> None:
    """'kind of' must not be split into nothing; 'so' inside another word is not matched."""
    spans = match_phrases("kind of so", TUNING.filler_phrases)
    assert [s.phrase for s in spans] == ["kind of", "so"]


def test_partial_word_is_not_matched() -> None:
    assert match_phrases("umbrella summary likely", TUNING.filler_phrases) == []


def test_apostrophe_word_is_one_token() -> None:
    assert match_phrases("don't you know", ("you know",)) == [
        PhraseSpan(phrase="you know", start=6, end=14)
    ]


def test_configurable_list_is_respected() -> None:
    spans = match_phrases("um matlab", ("matlab",))
    assert [s.phrase for s in spans] == ["matlab"]


def test_count_phrases_for_hedges() -> None:
    text = "I think maybe it works, I think so"
    assert count_phrases(text, TUNING.hedging_phrases) == 3


def test_filler_counts_sorted_by_frequency() -> None:
    counts = filler_counts(match_phrases("um um um like", TUNING.filler_phrases))
    assert [(c.phrase, c.count) for c in counts] == [("um", 3), ("like", 1)]


# --- speech stats: wpm, pauses, hesitations, pace variance ----------------------------------


def test_wpm_on_known_fixture_is_120() -> None:
    """FR-XRAY-2: 90 words at 500 ms each back-to-back = 45 s = 120 wpm."""
    words = _seq(_n(90), dur_ms=500)
    stats = speech_stats(words, TUNING)
    assert stats.word_count == 90
    assert stats.speaking_ms == 45_000
    assert stats.wpm == pytest.approx(120.0)


def test_wpm_zero_for_empty_turn() -> None:
    stats = speech_stats([], TUNING)
    assert stats.wpm == 0.0
    assert stats.pauses_ms == ()
    assert stats.hesitations == 0


def test_gap_at_pause_minimum_is_a_pause() -> None:
    """Pause = gap >= PAUSE_MIN_MS (700 by default)."""
    words = [
        WordTiming(word="a", start_ms=0, end_ms=100, confidence=1),
        WordTiming(word="b", start_ms=100 + TUNING.pause_min_ms, end_ms=900, confidence=1),
    ]
    assert speech_stats(words, TUNING).pauses_ms == (TUNING.pause_min_ms,)


def test_gap_below_pause_minimum_is_not_a_pause() -> None:
    words = [
        WordTiming(word="a", start_ms=0, end_ms=100, confidence=1),
        WordTiming(word="b", start_ms=100 + TUNING.pause_min_ms - 1, end_ms=900, confidence=1),
    ]
    stats = speech_stats(words, TUNING)
    assert stats.pauses_ms == ()
    assert stats.hesitations == 1  # the gap is still a hesitation (>= hesitation_min_ms)


def test_hesitation_gap_band() -> None:
    """Gaps in [HESITATION_MIN, PAUSE_MIN) are hesitations; shorter gaps are neither."""
    lo = TUNING.hesitation_min_ms
    words = [
        WordTiming(word="a", start_ms=0, end_ms=100, confidence=1),
        WordTiming(word="b", start_ms=100 + lo - 1, end_ms=200 + lo, confidence=1),  # gap lo-1
        WordTiming(word="c", start_ms=200 + 2 * lo, end_ms=300 + 2 * lo, confidence=1),  # gap lo
    ]
    stats = speech_stats(words, TUNING)
    assert stats.hesitations == 1
    assert stats.pauses_ms == ()


def test_repeated_word_counts_as_hesitation() -> None:
    words = _seq(["I", "I", "think", "think", "so"], gap_ms=0)
    assert speech_stats(words, TUNING).hesitations == 2


def test_pace_variance_zero_for_uniform_speech() -> None:
    stats = speech_stats(_seq(_n(60), dur_ms=500), TUNING)
    assert stats.window_wpm  # windows produced
    assert all(v == pytest.approx(stats.window_wpm[0]) for v in stats.window_wpm)


def test_pace_variance_positive_for_burst_then_slow() -> None:
    fast = _seq(_n(40), dur_ms=200)  # 8 s, 40 words
    slow = _seq(_n(10), dur_ms=1000, start=fast[-1].end_ms)  # 10 s, 10 words
    stats = speech_stats(fast + slow, TUNING)
    assert len(stats.window_wpm) >= 2
    assert max(stats.window_wpm) > min(stats.window_wpm)


def test_combine_sums_counts_and_concatenates_windows() -> None:
    a = speech_stats(_seq(_n(90), dur_ms=500), TUNING)
    b = speech_stats(_seq(_n(90), dur_ms=500), TUNING)
    both = combine([a, b])
    assert both.word_count == 180
    assert both.speaking_ms == a.speaking_ms + b.speaking_ms
    assert both.wpm == pytest.approx(120.0)
    assert both.window_wpm == a.window_wpm + b.window_wpm


# --- acoustic confidence -----------------------------------------------------------------


def test_acoustic_confidence_none_without_timing_information() -> None:
    assert acoustic_confidence(speech_stats([], TUNING), TUNING) is None
    assert acoustic_confidence(speech_stats(_seq(["solo"]), TUNING), TUNING) is None


def test_fluent_steady_speech_scores_one() -> None:
    score = acoustic_confidence(speech_stats(_seq(_n(90), dur_ms=500), TUNING), TUNING)
    assert score == pytest.approx(1.0)


def test_many_pauses_lower_confidence() -> None:
    fluent = speech_stats(_seq(_n(20), dur_ms=500), TUNING)
    choppy = speech_stats(_seq(_n(20), dur_ms=500, gap_ms=1000), TUNING)
    f = acoustic_confidence(fluent, TUNING)
    c = acoustic_confidence(choppy, TUNING)
    assert f is not None
    assert c is not None
    assert c < f
    assert 0.0 <= c <= 1.0


def test_hesitations_lower_confidence_below_fluent() -> None:
    fluent = speech_stats(_seq(_n(20), dur_ms=500), TUNING)
    hesitant = speech_stats(_seq(_n(20), dur_ms=500, gap_ms=400), TUNING)
    f = acoustic_confidence(fluent, TUNING)
    h = acoustic_confidence(hesitant, TUNING)
    assert f is not None
    assert h is not None
    assert h < f


def test_confidence_is_bounded_in_unit_interval_under_extreme_input() -> None:
    awful = speech_stats(_seq(_n(30), dur_ms=50, gap_ms=5000), TUNING)
    score = acoustic_confidence(awful, TUNING)
    assert score is not None
    assert 0.0 <= score <= 1.0
    assert score < 0.6


# --- technical accuracy ------------------------------------------------------------------


def test_technical_accuracy_percentage_is_mean_times_100() -> None:
    """FR-XRAY-2: technical accuracy %."""
    assert technical_accuracy_pct([0.5, 1.0, 0.0]) == pytest.approx(50.0)


def test_technical_accuracy_zero_when_no_scores() -> None:
    assert technical_accuracy_pct([]) == 0.0
