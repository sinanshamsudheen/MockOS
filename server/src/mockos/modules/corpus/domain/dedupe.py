"""RAG.md §3: near-duplicate detection. The database returns cosine distance; similarity = 1 - d."""

from __future__ import annotations


def similarity_from_distance(distance: float) -> float:
    return 1.0 - distance


def is_duplicate(similarity: float, threshold: float) -> bool:
    return similarity > threshold
