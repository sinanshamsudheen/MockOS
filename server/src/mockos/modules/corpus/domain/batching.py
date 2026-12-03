"""Split a sequence into chunks of at most ``size`` (EMBEDDING_BATCH_SIZE, RAG.md §3)."""

from __future__ import annotations

from collections.abc import Sequence


def batched[T](items: Sequence[T], size: int) -> list[list[T]]:
    if size < 1:
        raise ValueError("batch size must be >= 1")
    return [list(items[i : i + size]) for i in range(0, len(items), size)]
