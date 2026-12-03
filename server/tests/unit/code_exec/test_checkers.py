"""FR-CODE-3: output comparison checkers (exact, tokens, float, unordered_lines)."""

import pytest

from mockos.modules.code_exec.domain.checkers import matches
from mockos.modules.code_exec.domain.models import Checker


@pytest.mark.parametrize(
    ("expected", "actual", "ok"),
    [
        ("1 2\n", "1 2", True),  # trailing newline ignored
        ("1 2  \n3\n", "1 2\n3\n", True),  # trailing spaces per line ignored
        ("1  2", "1 2", False),  # interior whitespace is significant
        ("a\r\nb\r\n", "a\nb", True),  # CRLF normalised
        ("a\n\nb", "a\nb", False),  # blank line is significant
        ("  x", "x", False),  # leading whitespace is significant
    ],
)
def test_exact_trims_trailing_whitespace_only(expected: str, actual: str, ok: bool) -> None:
    assert matches(Checker.EXACT, expected, actual) is ok


def test_tokens_ignores_all_whitespace_layout() -> None:
    """FR-CODE-3: tokens checker compares whitespace-separated tokens."""
    assert matches(Checker.TOKENS, "1 2\n3", "1\n2   3\n")
    assert not matches(Checker.TOKENS, "1 2 3", "1 2")


def test_float_accepts_within_1e6_and_rejects_beyond() -> None:
    """FR-CODE-3: float checker uses a 1e-6 tolerance."""
    assert matches(Checker.FLOAT, "0.333333", "0.3333331")
    assert not matches(Checker.FLOAT, "1.0", "1.5")
    assert not matches(Checker.FLOAT, "3.14159", "3.14")


def test_float_requires_equal_non_numeric_tokens_and_counts() -> None:
    assert matches(Checker.FLOAT, "yes 2.0", "yes 2")
    assert not matches(Checker.FLOAT, "yes 2.0", "no 2")
    assert not matches(Checker.FLOAT, "1.0 2.0", "1.0")


def test_unordered_lines_ignores_line_order() -> None:
    assert matches(Checker.UNORDERED_LINES, "b\na\nc\n", "a\nc\nb")
    assert not matches(Checker.UNORDERED_LINES, "a\nb", "a\na")
