"""Deterministic speech metrics (FR-XRAY-2, FR-EVAL-1). Pure; no I/O.

Fillers are matched on letter tokens (case-insensitive) with multi-word phrases matched
greedily, longest first, and never overlapping. Spans are character offsets into the turn
text so the frontend can highlight them inline.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from itertools import pairwise

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.evaluation.domain.models import EvaluationTuning, WordTiming

MS_PER_MINUTE = 60_000
MIN_WORDS_FOR_ACOUSTIC = 2
PERCENT = 100.0
_LETTER_TOKEN = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)*")


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class PhraseSpan(_Frozen):
    phrase: str  # canonical lower-case, single-spaced
    start: int  # character offset (inclusive)
    end: int  # character offset (exclusive)


class PhraseCount(_Frozen):
    phrase: str
    count: int


class SpeechStats(_Frozen):
    """Timing statistics for one turn; additive across turns via :func:`combine`."""

    word_count: int = Field(ge=0)
    speaking_ms: int = Field(ge=0)
    pauses_ms: tuple[int, ...] = ()
    hesitations: int = Field(ge=0, default=0)
    window_wpm: tuple[float, ...] = ()

    @property
    def wpm(self) -> float:
        if self.speaking_ms <= 0:
            return 0.0
        return self.word_count / (self.speaking_ms / MS_PER_MINUTE)


def _canonical(phrase: str) -> tuple[str, ...]:
    return tuple(t.lower() for t in _LETTER_TOKEN.findall(phrase))


def match_phrases(text: str, phrases: Iterable[str]) -> list[PhraseSpan]:
    """Find non-overlapping phrase occurrences, longest phrase first at each position."""
    parts = sorted(
        {p for p in (_canonical(ph) for ph in phrases) if p},
        key=len,
        reverse=True,
    )
    tokens = [(m.group(0).lower(), m.start(), m.end()) for m in _LETTER_TOKEN.finditer(text)]
    spans: list[PhraseSpan] = []
    i = 0
    while i < len(tokens):
        for phrase in parts:
            n = len(phrase)
            if tuple(t[0] for t in tokens[i : i + n]) == phrase:
                spans.append(
                    PhraseSpan(
                        phrase=" ".join(phrase),
                        start=tokens[i][1],
                        end=tokens[i + n - 1][2],
                    )
                )
                i += n
                break
        else:
            i += 1
    return spans


def count_phrases(text: str, phrases: Iterable[str]) -> int:
    return len(match_phrases(text, phrases))


def filler_counts(spans: Sequence[PhraseSpan]) -> list[PhraseCount]:
    """Per-phrase counts, most frequent first, ties broken alphabetically."""
    tally: dict[str, int] = {}
    for span in spans:
        tally[span.phrase] = tally.get(span.phrase, 0) + 1
    ordered = sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))
    return [PhraseCount(phrase=p, count=c) for p, c in ordered]


def combine(stats: Sequence[SpeechStats]) -> SpeechStats:
    windows: list[float] = []
    for s in stats:
        windows.extend(s.window_wpm)
    return SpeechStats(
        word_count=sum(s.word_count for s in stats),
        speaking_ms=sum(s.speaking_ms for s in stats),
        pauses_ms=tuple(p for s in stats for p in s.pauses_ms),
        hesitations=sum(s.hesitations for s in stats),
        window_wpm=tuple(windows),
    )


def _window_rates(words: Sequence[WordTiming], window_ms: int) -> tuple[float, ...]:
    """Words per minute in fixed windows over the speaking span; silent windows count as 0."""
    first = words[0].start_ms
    span = max(w.end_ms for w in words) - first
    if span <= 0 or window_ms <= 0:
        return ()
    buckets = math.ceil(span / window_ms)
    counts = [0] * buckets
    for w in words:
        counts[min((w.start_ms - first) // window_ms, buckets - 1)] += 1
    return tuple(
        count / (min(window_ms, span - i * window_ms) / MS_PER_MINUTE)
        for i, count in enumerate(counts)
    )


def speech_stats(words: Sequence[WordTiming], tuning: EvaluationTuning) -> SpeechStats:
    """Pauses (gap >= pause_min), hesitations (short gap band or repeated word), pace windows."""
    if not words:
        return SpeechStats(word_count=0, speaking_ms=0)
    pairs = list(pairwise(words))
    gaps = [max(0, nxt.start_ms - cur.end_ms) for cur, nxt in pairs]
    pauses = tuple(g for g in gaps if g >= tuning.pause_min_ms)
    short_gaps = sum(1 for g in gaps if tuning.hesitation_min_ms <= g < tuning.pause_min_ms)
    repeats = sum(1 for cur, nxt in pairs if cur.word.lower() == nxt.word.lower())
    speaking_ms = max(w.end_ms for w in words) - words[0].start_ms
    return SpeechStats(
        word_count=len(words),
        speaking_ms=speaking_ms,
        pauses_ms=pauses,
        hesitations=short_gaps + repeats,
        window_wpm=_window_rates(words, tuning.pace_window_ms),
    )


def pace_variance(stats: SpeechStats) -> float:
    """Population variance of the windowed words-per-minute series."""
    rates = stats.window_wpm
    if not rates:
        return 0.0
    mean = sum(rates) / len(rates)
    return sum((r - mean) ** 2 for r in rates) / len(rates)


def _coefficient_of_variation(rates: Sequence[float]) -> float:
    if not rates:
        return 0.0
    mean = sum(rates) / len(rates)
    if mean <= 0:
        return 0.0
    return math.sqrt(sum((r - mean) ** 2 for r in rates) / len(rates)) / mean


def _clamp_unit(value: float) -> float:
    return min(1.0, max(0.0, value))


def acoustic_confidence(stats: SpeechStats, tuning: EvaluationTuning) -> float | None:
    """Acoustic confidence in [0, 1] from pauses, hesitations and rate variance.

    ``None`` when there is too little timing information (fewer than two words).
    """
    if stats.word_count < MIN_WORDS_FOR_ACOUSTIC or stats.speaking_ms <= 0:
        return None
    minutes = stats.speaking_ms / MS_PER_MINUTE
    pause_penalty = _clamp_unit(len(stats.pauses_ms) / minutes / tuning.pauses_per_min_saturation)
    hesitation_penalty = _clamp_unit(
        stats.hesitations / minutes / tuning.hesitations_per_min_saturation
    )
    pace_penalty = _clamp_unit(
        _coefficient_of_variation(stats.window_wpm) / tuning.pace_cv_saturation
    )
    weights = (
        tuning.acoustic_pause_weight
        + tuning.acoustic_hesitation_weight
        + tuning.acoustic_pace_weight
    )
    penalty = (
        tuning.acoustic_pause_weight * pause_penalty
        + tuning.acoustic_hesitation_weight * hesitation_penalty
        + tuning.acoustic_pace_weight * pace_penalty
    ) / weights
    return _clamp_unit(1.0 - penalty)


def technical_accuracy_pct(scores: Sequence[float]) -> float:
    """Mean technical accuracy as a percentage (0 when nothing was scored)."""
    if not scores:
        return 0.0
    return _clamp_unit(sum(scores) / len(scores)) * PERCENT
