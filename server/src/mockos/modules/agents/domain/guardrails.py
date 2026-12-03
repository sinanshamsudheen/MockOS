"""Spoken-output guardrails (AI_AGENTS.md §8).

Order matters: handoff tags are parsed first, then code blocks are detected (before markdown
is stripped so the fence signal survives), then markdown is stripped, then the word cap runs
last so it never cuts a tag in half.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Final

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import AgentId

CODE_REPLACEMENT: Final = "I've put it in the editor."

_HANDOFF_RE: Final = re.compile(
    r"""<\s*handoff\s+to\s*=\s*["']([^"']*)["']\s*/?\s*>""", re.IGNORECASE
)
_FENCED_CODE_RE: Final = re.compile(r"```[\s\S]*?(?:```|\Z)")
_SPEAKER_PREFIX_RE: Final = re.compile(
    r"^\s*\[(?:Technical Lead|HR Manager|Stress Tester|Candidate)\]:\s*"
)

# Ordered: images before links, bold before italic, strip headings/bullets/quotes per line.
_MARKDOWN_RULES: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (re.compile(r"!\[([^\]]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
    (re.compile(r"^\s*(?:[-*_]\s*){3,}$", re.MULTILINE), " "),
    (re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE), ""),
    (re.compile(r"^\s*>\s?", re.MULTILINE), ""),
    (re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+", re.MULTILINE), ""),
    (re.compile(r"(\*\*|__)(.+?)\1"), r"\2"),
    (re.compile(r"~~(.+?)~~"), r"\1"),
    (re.compile(r"(?<![\w*])\*(?![\s*])(.+?)(?<![\s*])\*(?![\w*])"), r"\1"),
    (re.compile(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)"), r"\1"),
    (re.compile(r"`([^`]*)`"), r"\1"),
)

# Stress Tester deny-list (AI_AGENTS.md §2, §8). A bare "your <noun>" is common in technical
# speech ("your background job", "your race condition"), so personal-attribute terms only match
# when they are the subject of a judgement or a question about the candidate.
_PERSONAL_ATTRIBUTE: Final = (
    r"(?:age|gender|race|religion|caste|sexuality|disability|marital status|family status|"
    r"accent|looks|appearance|face|weight|dress|hair|clothes|background|origin|hometown|village)"
)
_JUDGEMENT_PREDICATE: Final = (
    r"(?:is|isn't|are|aren't|was|wasn't|makes?|seems?|looks?|doesn't|does|has|have|clearly|"
    r"really|too|so|matters?|means?|suits?|suited)"
)
_STRESS_DENY_PATTERNS: Final[tuple[str, ...]] = (
    rf"\byour {_PERSONAL_ATTRIBUTE}\s+{_JUDGEMENT_PREDICATE}\b",
    rf"\b(?:does|do|did) your {_PERSONAL_ATTRIBUTE} (?:have|matter|mean|change)\b",
    rf"\b(?:anyone|someone|people|candidates) with your {_PERSONAL_ATTRIBUTE}\b",
    r"\b(?:too|so) (?:old|young) (?:for|to)\b",
    r"\bpregnan\w*",
    r"\bhow you (?:speak|pronounce)\b",
    r"\b(?:ugly|overweight|hideous)\b",
    r"\bwhere (?:are|do|did) you (?:really |actually )?(?:from|come from)\b",
    r"\bwhere (?:you're|you are|you) (?:really |actually )?(?:from|come from)\b",
    r"\b(?:idiot|stupid|dumb|moron|pathetic|worthless|imbecile)\b",
)


def compile_stress_deny_list(extra_patterns: Sequence[str] = ()) -> re.Pattern[str]:
    """Built-in deny patterns plus caller-supplied ones (e.g. a slur list kept outside source)."""
    return re.compile("|".join((*_STRESS_DENY_PATTERNS, *extra_patterns)), re.IGNORECASE)


DEFAULT_STRESS_DENY: Final = compile_stress_deny_list()


class SpokenResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    handoff_to: AgentId | None = None
    blocked: bool = False
    code_removed: bool = False


def parse_handoff(text: str, speaker: AgentId) -> tuple[str, AgentId | None]:
    """Strip every handoff tag; return the first valid target that is not the speaker."""
    target: AgentId | None = None
    for match in _HANDOFF_RE.finditer(text):
        if target is not None:
            continue
        try:
            candidate = AgentId(match.group(1).strip().lower())
        except ValueError:
            continue
        if candidate is not speaker:
            target = candidate
    return _HANDOFF_RE.sub("", text), target


def strip_markdown(text: str) -> str:
    for pattern, replacement in _MARKDOWN_RULES:
        text = pattern.sub(replacement, text)
    return text


def cap_words(text: str, max_words: int) -> str:
    """Truncate to ``max_words`` words (whitespace-normalised)."""
    if max_words < 1:
        raise ValueError("max_words must be >= 1")
    return " ".join(text.split()[:max_words])


def is_stress_blocked(text: str, deny: re.Pattern[str] = DEFAULT_STRESS_DENY) -> bool:
    return deny.search(text) is not None


def postprocess_spoken(
    speaker: AgentId,
    text: str,
    *,
    max_words: int,
    deny: re.Pattern[str] = DEFAULT_STRESS_DENY,
) -> SpokenResult:
    """Apply the spoken-output guardrails in order. Pure."""
    if speaker is AgentId.STRESS and is_stress_blocked(text, deny):
        return SpokenResult(text="", blocked=True)

    text, handoff_to = parse_handoff(text, speaker)
    text = _SPEAKER_PREFIX_RE.sub("", text)

    code_removed = _FENCED_CODE_RE.search(text) is not None
    if code_removed:
        text = _FENCED_CODE_RE.sub(f" {CODE_REPLACEMENT} ", text)

    text = strip_markdown(text)
    text = " ".join(text.split())
    text = cap_words(text, max_words)
    return SpokenResult(text=text, handoff_to=handoff_to, code_removed=code_removed)
