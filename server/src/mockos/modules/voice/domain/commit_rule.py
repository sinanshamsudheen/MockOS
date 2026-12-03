"""Speculation commit rule (VOICE_PIPELINE.md §3, FR-VOICE-1).

A speculative LLM response, started on an eager end-of-turn transcript, is kept when the
committed transcript is the same words (case and punctuation ignored) or the same words plus
at most ``max_filler_append`` filler words. Anything else restarts the turn.
"""

from __future__ import annotations

import re
from collections.abc import Collection

_NON_WORD = re.compile(r"[^\w\s]")
_APOSTROPHE = re.compile(r"['\u2019]")


def normalize_transcript(text: str) -> tuple[str, ...]:
    """Lowercase, drop apostrophes, turn punctuation into spaces, split into words."""
    cleaned = _NON_WORD.sub(" ", _APOSTROPHE.sub("", text.casefold()))
    return tuple(cleaned.split())


def can_commit_speculation(
    eager: str,
    final: str,
    *,
    fillers: Collection[str],
    max_filler_append: int,
) -> bool:
    eager_words = normalize_transcript(eager)
    final_words = normalize_transcript(final)
    if final_words == eager_words:
        return True
    if len(final_words) <= len(eager_words) or final_words[: len(eager_words)] != eager_words:
        return False
    appended = final_words[len(eager_words) :]
    filler_set = {f.casefold() for f in fillers}
    return len(appended) <= max_filler_append and all(w in filler_set for w in appended)
