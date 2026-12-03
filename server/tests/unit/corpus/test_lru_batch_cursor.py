"""In-process LRU cache for hint embeddings, batching, and keyset cursors (API.md §1)."""

from datetime import UTC, datetime
from uuid import UUID

import pytest

from mockos.modules.corpus.domain.batching import batched
from mockos.modules.corpus.domain.cursor import decode_cursor, encode_cursor
from mockos.modules.corpus.domain.lru import LruCache


def test_lru_evicts_least_recently_used() -> None:
    cache: LruCache[str, int] = LruCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1  # refreshes "a"
    cache.put("c", 3)  # evicts "b"
    assert cache.get("b") is None
    assert cache.get("a") == 1
    assert cache.get("c") == 3
    assert len(cache) == 2


def test_lru_put_existing_key_updates_value_without_growth() -> None:
    cache: LruCache[str, int] = LruCache(2)
    cache.put("a", 1)
    cache.put("a", 9)
    assert cache.get("a") == 9
    assert len(cache) == 1


def test_lru_rejects_non_positive_capacity() -> None:
    with pytest.raises(ValueError):
        LruCache[str, int](0)


def test_batched_splits_into_chunks_of_at_most_size() -> None:
    assert batched([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]]
    assert batched([], 3) == []


def test_batched_rejects_non_positive_size() -> None:
    with pytest.raises(ValueError):
        batched([1], 0)


def test_cursor_round_trip() -> None:
    created = datetime(2026, 12, 3, 10, 30, tzinfo=UTC)
    qid = UUID("0190f2a0-0000-7000-8000-000000000001")
    assert decode_cursor(encode_cursor(created, qid)) == (created, qid)


@pytest.mark.parametrize("raw", ["", "not-base64!!", "eyJ4IjoxfQ"])
def test_cursor_rejects_garbage(raw: str) -> None:
    with pytest.raises(ValueError):
        decode_cursor(raw)
