"""Spoken guardrails (AI_AGENTS.md §3, §8): handoff parsing, markdown, code, word cap, deny-list."""

from __future__ import annotations

import pytest

from mockos.modules.agents.domain.guardrails import (
    CODE_REPLACEMENT,
    cap_words,
    compile_stress_deny_list,
    is_stress_blocked,
    parse_handoff,
    postprocess_spoken,
    strip_markdown,
)
from mockos.shared.types import AgentId

MAX = 60


# --- handoff tags -------------------------------------------------------------------


def test_handoff_is_stripped_and_target_parsed() -> None:
    """AI_AGENTS §3: handoff tag is removed before TTS and the target is returned."""
    text, target = parse_handoff('Good point. <handoff to="hr"/>', AgentId.TECHNICAL)
    assert text == "Good point. "
    assert target is AgentId.HR


def test_unknown_handoff_target_is_stripped_and_ignored() -> None:
    text, target = parse_handoff('Hmm <handoff to="janitor"/> ok', AgentId.HR)
    assert "handoff" not in text
    assert target is None


def test_handoff_to_self_is_ignored() -> None:
    _, target = parse_handoff('<handoff to="hr"/>', AgentId.HR)
    assert target is None


def test_first_valid_handoff_wins_and_all_tags_are_removed() -> None:
    text, target = parse_handoff(
        '<handoff to="x"/> A <handoff to="stress"/> B <handoff to="hr"/>', AgentId.TECHNICAL
    )
    assert target is AgentId.STRESS
    assert "<handoff" not in text


def test_handoff_tolerates_single_quotes_and_case() -> None:
    _, target = parse_handoff("<handoff to='HR' />", AgentId.TECHNICAL)
    assert target is AgentId.HR


# --- markdown -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("markdown", "plain"),
    [
        ("**bold** and __strong__", "bold and strong"),
        ("*italic* and _em_", "italic and em"),
        ("## Heading", "Heading"),
        ("- one\n- two", "one two"),
        ("1. first\n2. second", "first second"),
        ("see [the docs](https://example.com)", "see the docs"),
        ("use `dict.get`", "use dict.get"),
        ("> quoted", "quoted"),
        ("~~gone~~ kept", "gone kept"),
    ],
)
def test_markdown_is_stripped(markdown: str, plain: str) -> None:
    assert " ".join(strip_markdown(markdown).split()) == plain


def test_identifiers_with_underscores_survive() -> None:
    assert strip_markdown("call my_var_name here") == "call my_var_name here"


# --- code -----------------------------------------------------------------------------


def test_fenced_code_is_replaced_with_editor_phrase() -> None:
    """AI_AGENTS §8, CODE_EXECUTION §4: code is never spoken; the panelist points at the editor."""
    result = postprocess_spoken(
        AgentId.TECHNICAL,
        "Try this:\n```python\ndef f(x):\n    return x\n```\nThen tell me why.",
        max_words=MAX,
    )
    assert CODE_REPLACEMENT in result.text
    assert "def f" not in result.text
    assert "return x" not in result.text
    assert result.code_removed is True


def test_unclosed_fence_is_also_removed() -> None:
    result = postprocess_spoken(AgentId.HR, "Look here ```print(1)", max_words=MAX)
    assert "print" not in result.text
    assert CODE_REPLACEMENT in result.text


def test_text_without_code_is_not_flagged() -> None:
    result = postprocess_spoken(AgentId.HR, "Tell me about a conflict.", max_words=MAX)
    assert result.code_removed is False
    assert CODE_REPLACEMENT not in result.text


# --- word cap -------------------------------------------------------------------------


def test_word_cap_truncates() -> None:
    """AI_AGENTS §8: spoken output capped at SPOKEN_MAX_WORDS."""
    text = " ".join(f"w{i}" for i in range(100))
    capped = cap_words(text, 10)
    assert len(capped.split()) == 10


def test_word_cap_leaves_short_text_alone() -> None:
    assert cap_words("short text", 60) == "short text"


def test_word_cap_rejects_non_positive() -> None:
    with pytest.raises(ValueError):
        cap_words("x", 0)


def test_postprocess_caps_after_stripping_so_tags_never_split() -> None:
    long = "**" + " ".join(["word"] * 80) + '** <handoff to="hr"/>'
    result = postprocess_spoken(AgentId.TECHNICAL, long, max_words=20)
    assert len(result.text.split()) <= 20
    assert result.handoff_to is AgentId.HR
    assert "<handoff" not in result.text


def test_echoed_speaker_label_is_removed() -> None:
    result = postprocess_spoken(AgentId.HR, "[HR Manager]: Tell me more.", max_words=MAX)
    assert result.text == "Tell me more."


# --- stress deny-list -----------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "Honestly your accent makes this hard to follow.",
        "Your background clearly isn't suited for this.",
        "You look nervous, your appearance is distracting.",
        "What does your age have to do with this?",
        "That is a stupid answer.",
        "Where are you really from?",
        "Why would anyone with your background get this wrong?",
    ],
)
def test_stress_deny_list_blocks_personal_attacks(line: str) -> None:
    """AI_AGENTS §2/§8: Stress Tester output touching personal attributes is blocked."""
    result = postprocess_spoken(AgentId.STRESS, line, max_words=MAX)
    assert result.blocked is True
    assert result.text == ""


@pytest.mark.parametrize(
    "line",
    [
        "Your solution has a race condition under contention.",
        "Explain how the background thread shares state.",
        "What is the accent on that API's default parameter?",
        "Why does your hash table degrade under heavy load?",
        "How does your background job retry on failure?",
        "Fix your race condition before you submit.",
        "Point the client at your origin server instead.",
        "Normalise your weight matrix before the update.",
    ],
)
def test_deny_list_allows_technical_phrasing(line: str) -> None:
    assert is_stress_blocked(line) is False
    assert postprocess_spoken(AgentId.STRESS, line, max_words=MAX).blocked is False


def test_deny_list_applies_only_to_stress_tester() -> None:
    line = "That's a stupid approach."
    assert postprocess_spoken(AgentId.TECHNICAL, line, max_words=MAX).blocked is False
    assert postprocess_spoken(AgentId.STRESS, line, max_words=MAX).blocked is True


def test_stress_pressure_is_allowed() -> None:
    """Stress is allowed to be sharp about the answer itself."""
    line = "You said O of n. Prove it, because I doubt it."
    result = postprocess_spoken(AgentId.STRESS, line, max_words=MAX)
    assert result.blocked is False
    assert result.text == line


def test_extra_deny_patterns_extend_the_built_in_list() -> None:
    """Slur or site-specific terms are supplied by the caller, not hardcoded in the module."""
    deny = compile_stress_deny_list(["zzblockedzz"])
    assert is_stress_blocked("that is a zzblockedzz answer", deny) is True
    assert (
        postprocess_spoken(AgentId.STRESS, "zzblockedzz", max_words=MAX, deny=deny).blocked is True
    )
    assert is_stress_blocked("that is a zzblockedzz answer") is False
