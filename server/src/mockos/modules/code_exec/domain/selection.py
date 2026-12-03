"""Problem selection for a session (pure, deterministic)."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from mockos.modules.code_exec.domain.models import ProblemMeta
from mockos.shared.types import Difficulty


def select_problem(
    catalog: Sequence[ProblemMeta],
    *,
    session_id: UUID,
    company_slug: str | None = None,
    difficulty: Difficulty | None = None,
    tags: Sequence[str] = (),
) -> ProblemMeta | None:
    """Filter by difficulty and tag overlap, prefer company-tagged problems, then fall back to
    company-agnostic ones. The pick is ``session_id`` mod the sorted candidates, so repeated
    calls for one session agree."""
    candidates = [
        p
        for p in catalog
        if (difficulty is None or p.difficulty is difficulty)
        and (not tags or set(tags) & set(p.tags))
    ]
    if company_slug is not None:
        tagged = [p for p in candidates if company_slug in p.company_slugs]
        candidates = tagged or [p for p in candidates if not p.company_slugs]
    if not candidates:
        return None
    ordered = sorted(candidates, key=lambda p: p.slug)
    return ordered[session_id.int % len(ordered)]
