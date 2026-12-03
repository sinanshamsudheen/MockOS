"""Compact word-timing codec (DATABASE.md §5). Pure; stdlib + domain models only.

Wire format (little endian), one record per word, in text order:

* Normal record, 5 bytes: ``start_delta u16 | dur_ms u16 | conf u8``
  - ``start_delta`` is ``start_ms - previous_start_ms`` where the first word's previous start
    is ``base_ms`` (the segment start).
  - ``conf`` is the confidence quantised to ``0..255`` (``round(conf * 255)``).
* Escape record, 11 bytes, used when ``start_delta >= 0xFFFF`` or ``dur_ms >= 0xFFFF``:
  ``0xFFFF u16 | start_delta u32 | dur_ms u32 | conf u8``.
  The sentinel sits in the ``start_delta`` slot, so a real delta is never misread: any value
  that would equal the sentinel is written through the escape path.

Words are not stored as text: on decode the words are the whitespace-separated tokens of the
segment text (``text.split()``), so the record count must equal the token count.

Rules enforced: starts must be non-decreasing and >= ``base_ms`` (a negative delta cannot be
represented); deltas and durations must fit in ``u32`` for the escape path.
"""

from __future__ import annotations

import struct

from mockos.modules.evaluation.domain.models import WordTiming

ESCAPE_MARKER = 0xFFFF
MAX_U16 = 0xFFFF
MAX_U32 = 0xFFFF_FFFF
CONF_SCALE = 255

_NORMAL = struct.Struct("<HHB")  # start_delta, dur, conf (5 bytes)
_ESCAPE_BODY = struct.Struct("<IIB")  # start_delta, dur, conf (9 bytes, after the marker)
_MARKER = struct.Struct("<H")
_HEAD_LEN = _MARKER.size


def _quantise(conf: float) -> int:
    return round(conf * CONF_SCALE)


def encode_words(words: list[WordTiming], *, base_ms: int) -> bytes:
    """Encode word timings relative to ``base_ms`` (the segment start)."""
    out = bytearray()
    prev_start = base_ms
    for word in words:
        if word.start_ms < base_ms:
            raise ValueError("word starts before base_ms")
        if word.start_ms < prev_start:
            raise ValueError("word starts must be monotonic (non-decreasing)")
        delta = word.start_ms - prev_start
        dur = word.end_ms - word.start_ms
        conf = _quantise(word.confidence)
        if delta >= ESCAPE_MARKER or dur >= ESCAPE_MARKER:
            if delta > MAX_U32 or dur > MAX_U32:
                raise ValueError("word delta or duration exceeds u32 escape range")
            out += _MARKER.pack(ESCAPE_MARKER) + _ESCAPE_BODY.pack(delta, dur, conf)
        else:
            out += _NORMAL.pack(delta, dur, conf)
        prev_start = word.start_ms
    return bytes(out)


def decode_words(blob: bytes, text: str, *, base_ms: int) -> list[WordTiming]:
    """Decode a blob, recovering the word strings from ``text.split()``."""
    tokens = text.split()
    records: list[tuple[int, int, int]] = []
    offset = 0
    prev_start = base_ms
    while offset < len(blob):
        if offset + _HEAD_LEN > len(blob):
            raise ValueError("word timing blob is truncated or malformed")
        (first,) = _MARKER.unpack_from(blob, offset)
        if first == ESCAPE_MARKER:
            end = offset + _HEAD_LEN + _ESCAPE_BODY.size
            if end > len(blob):
                raise ValueError("word timing blob is truncated or malformed")
            delta, dur, conf = _ESCAPE_BODY.unpack_from(blob, offset + _HEAD_LEN)
        else:
            end = offset + _NORMAL.size
            if end > len(blob):
                raise ValueError("word timing blob is truncated or malformed")
            delta, dur, conf = _NORMAL.unpack_from(blob, offset)
        offset = end
        start = prev_start + delta
        records.append((start, start + dur, conf))
        prev_start = start
    if len(records) != len(tokens):
        raise ValueError(
            f"token count mismatch: blob has {len(records)} words, text has {len(tokens)} tokens"
        )
    return [
        WordTiming(
            word=token,
            start_ms=start,
            end_ms=end_ms,
            confidence=conf / CONF_SCALE,
        )
        for token, (start, end_ms, conf) in zip(tokens, records, strict=True)
    ]
