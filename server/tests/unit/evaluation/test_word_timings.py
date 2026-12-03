"""DATABASE.md §5 word-timing codec: round-trip, escape scheme and validation."""

from __future__ import annotations

import pytest

from mockos.modules.evaluation.domain.models import WordTiming
from mockos.modules.evaluation.domain.word_timings import (
    CONF_SCALE,
    ESCAPE_MARKER,
    MAX_U16,
    decode_words,
    encode_words,
)

CONF_TOLERANCE = 1 / CONF_SCALE


def _w(text: str, start: int, end: int, conf: float = 0.9) -> WordTiming:
    return WordTiming(word=text, start_ms=start, end_ms=end, confidence=conf)


def test_roundtrip_preserves_timings_and_text_tokens() -> None:
    """FR-XRAY-2: word timings survive storage (DATABASE.md §5)."""
    words = [_w("I", 1000, 1200), _w("think", 1300, 1700), _w("so", 2600, 2800)]
    text = "I think so"
    blob = encode_words(words, base_ms=1000)
    decoded = decode_words(blob, text, base_ms=1000)
    assert [w.word for w in decoded] == ["I", "think", "so"]
    for original, back in zip(words, decoded, strict=True):
        assert back.start_ms == original.start_ms
        assert back.end_ms == original.end_ms
        assert abs(back.confidence - original.confidence) <= CONF_TOLERANCE


def test_record_size_is_five_bytes_per_word_for_small_deltas() -> None:
    words = [_w("a", 0, 100), _w("b", 200, 400)]
    assert len(encode_words(words, base_ms=0)) == 5 * len(words)


def test_empty_list_roundtrips_to_empty_blob() -> None:
    assert encode_words([], base_ms=0) == b""
    assert decode_words(b"", "", base_ms=0) == []


def test_confidence_quantisation_bounds() -> None:
    words = [_w("x", 0, 1, 0.0), _w("y", 1, 2, 1.0)]
    decoded = decode_words(encode_words(words, base_ms=0), "x y", base_ms=0)
    assert decoded[0].confidence == 0.0
    assert decoded[1].confidence == 1.0


def test_start_delta_above_u16_uses_escape_and_roundtrips() -> None:
    """Gaps > 65535 ms (a long silence) use the escape record, no clamping."""
    words = [_w("a", 0, 100), _w("b", 100_000, 100_200)]
    blob = encode_words(words, base_ms=0)
    decoded = decode_words(blob, "a b", base_ms=0)
    assert decoded[1].start_ms == 100_000
    assert decoded[1].end_ms == 100_200
    assert len(blob) > 5 * len(words)


def test_duration_above_u16_uses_escape_and_roundtrips() -> None:
    words = [_w("long", 500, 500 + MAX_U16 + 10, 0.5)]
    decoded = decode_words(encode_words(words, base_ms=500), "long", base_ms=500)
    assert decoded[0].start_ms == 500
    assert decoded[0].end_ms == 500 + MAX_U16 + 10


def test_delta_exactly_at_marker_is_escaped_not_misread() -> None:
    """A real delta equal to the marker value must not be confused with an escape."""
    words = [_w("a", ESCAPE_MARKER, ESCAPE_MARKER + 5)]
    decoded = decode_words(encode_words(words, base_ms=0), "a", base_ms=0)
    assert decoded[0].start_ms == ESCAPE_MARKER


def test_escape_and_normal_records_mix_in_one_blob() -> None:
    words = [_w("a", 0, 10), _w("b", 200_000, 200_010), _w("c", 200_020, 200_030)]
    decoded = decode_words(encode_words(words, base_ms=0), "a b c", base_ms=0)
    assert [w.start_ms for w in decoded] == [0, 200_000, 200_020]


def test_start_before_base_is_rejected() -> None:
    with pytest.raises(ValueError, match="base_ms"):
        encode_words([_w("a", 10, 20)], base_ms=50)


def test_non_monotonic_starts_are_rejected() -> None:
    """Negative start delta cannot be represented; the caller must sort first."""
    with pytest.raises(ValueError, match="monotonic"):
        encode_words([_w("a", 500, 600), _w("b", 400, 450)], base_ms=0)


def test_token_count_mismatch_is_rejected_on_decode() -> None:
    blob = encode_words([_w("a", 0, 10), _w("b", 20, 30)], base_ms=0)
    with pytest.raises(ValueError, match="token"):
        decode_words(blob, "only", base_ms=0)


def test_truncated_blob_is_rejected() -> None:
    blob = encode_words([_w("a", 0, 10)], base_ms=0)
    with pytest.raises(ValueError, match=r"truncated|malformed"):
        decode_words(blob[:-1], "a", base_ms=0)


def test_trailing_garbage_is_rejected() -> None:
    blob = encode_words([_w("a", 0, 10)], base_ms=0) + b"\x00"
    with pytest.raises(ValueError, match=r"truncated|malformed|token"):
        decode_words(blob, "a", base_ms=0)


def test_word_timing_rejects_end_before_start() -> None:
    with pytest.raises(ValueError):
        WordTiming(word="x", start_ms=10, end_ms=5, confidence=0.5)
