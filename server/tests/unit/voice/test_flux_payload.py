"""Flux TurnInfo extraction matches the Deepgram SDK v7 model (word start/end in seconds,
end_of_turn_confidence at top level). FR-VOICE-1 (speculation gate), FR-VOICE-7 (word times)."""

from __future__ import annotations

from mockos.modules.voice.providers.pipecat.flux_payload import end_of_turn_confidence, word_times


def test_end_of_turn_confidence_is_read_from_top_level() -> None:
    """FR-VOICE-1: the speculation gate reads the turn-level confidence, not a word's."""
    assert end_of_turn_confidence({"end_of_turn_confidence": 0.83, "words": []}) == 0.83


def test_missing_or_non_numeric_confidence_is_zero() -> None:
    assert end_of_turn_confidence({}) == 0.0
    assert end_of_turn_confidence({"end_of_turn_confidence": "0.9"}) == 0.0
    assert end_of_turn_confidence({"end_of_turn_confidence": True}) == 0.0
    assert end_of_turn_confidence(None) == 0.0


def test_word_times_convert_seconds_to_ms_anchored_to_origin() -> None:
    """FR-VOICE-7: Flux word start/end are seconds from stream start (SDK word model)."""
    result = {
        "words": [
            {"word": "Hello", "confidence": 0.97, "start": 1.25, "end": 1.6},
            {"word": "world", "confidence": 0.9, "start": 1.7, "end": 2.05},
        ]
    }
    words = word_times(result, origin_ms=10_000, default_start_ms=0, default_end_ms=0)
    assert [(w.word, w.start_ms, w.end_ms) for w in words] == [
        ("Hello", 11_250, 11_600),
        ("world", 11_700, 12_050),
    ]
    assert words[0].confidence == 0.97


def test_missing_word_times_fall_back_to_turn_bounds() -> None:
    """start/end are Optional in the SDK model; absent values use the turn's bounds."""
    result = {"words": [{"word": "trie", "confidence": 0.5}]}
    words = word_times(result, origin_ms=0, default_start_ms=400, default_end_ms=900)
    assert (words[0].start_ms, words[0].end_ms) == (400, 900)


def test_words_without_text_or_bad_payload_are_skipped() -> None:
    result = {"words": [{"word": ""}, {"confidence": 0.9}, "x", {"word": "ok", "confidence": 2.0}]}
    words = word_times(result, origin_ms=0, default_start_ms=0, default_end_ms=0)
    assert [w.word for w in words] == ["ok"]
    assert words[0].confidence == 1.0
    assert word_times("not a dict", origin_ms=0, default_start_ms=0, default_end_ms=0) == ()
