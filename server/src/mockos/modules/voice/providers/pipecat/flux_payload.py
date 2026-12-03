"""Deepgram Flux ``TurnInfo`` payload access (verified against the installed Pipecat source and
the Deepgram SDK v7 ``ListenV2TurnInfo`` / ``ListenV2TurnInfoWordsItem`` models).

Top level: ``end_of_turn_confidence`` (float, turn-level), ``transcript``, ``words``,
``audio_window_start`` / ``audio_window_end`` (seconds). Each word: ``word`` (str),
``confidence`` (float), ``start`` / ``end`` (optional, **seconds**, not ms). Times are relative
to the start of the Flux stream, so they are converted to ms and anchored to ``origin_ms``.
"""

from __future__ import annotations

from collections.abc import Mapping

from mockos.modules.voice.application.ports import WordTime


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def end_of_turn_confidence(result: object) -> float:
    """Turn-level EndOfTurn confidence; 0.0 when the payload lacks it."""
    if not isinstance(result, Mapping):
        return 0.0
    value = _number(result.get("end_of_turn_confidence"))
    return 0.0 if value is None else value


def word_times(
    result: object, *, origin_ms: int, default_start_ms: int, default_end_ms: int
) -> tuple[WordTime, ...]:
    """Words of a Flux TurnInfo payload. Missing ``start``/``end`` fall back to the turn bounds;
    words without text are skipped."""
    if not isinstance(result, Mapping):
        return ()
    raw = result.get("words")
    if not isinstance(raw, list):
        return ()
    words: list[WordTime] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        text = item.get("word")
        if not isinstance(text, str) or not text:
            continue
        start = _number(item.get("start"))
        end = _number(item.get("end"))
        confidence = _number(item.get("confidence"))
        words.append(
            WordTime(
                word=text,
                start_ms=default_start_ms if start is None else origin_ms + round(start * 1000),
                end_ms=default_end_ms if end is None else origin_ms + round(end * 1000),
                confidence=min(1.0, max(0.0, 0.0 if confidence is None else confidence)),
            )
        )
    return tuple(words)
