"""Output comparison rules (CODE_EXECUTION.md §2). Pure functions."""

from __future__ import annotations

import math

from mockos.modules.code_exec.domain.models import Checker

FLOAT_TOLERANCE = 1e-6


def _normalize_lines(text: str) -> str:
    """Trim trailing whitespace per line and trailing blank lines at the end."""
    lines = (line.rstrip() for line in text.replace("\r\n", "\n").split("\n"))
    return "\n".join(lines).rstrip()


def _float_tokens_match(expected: list[str], actual: list[str]) -> bool:
    if len(expected) != len(actual):
        return False
    for e, a in zip(expected, actual, strict=True):
        try:
            fe, fa = float(e), float(a)
        except ValueError:
            if e != a:
                return False
            continue
        if not math.isclose(fe, fa, rel_tol=FLOAT_TOLERANCE, abs_tol=FLOAT_TOLERANCE):
            return False
    return True


def matches(checker: Checker, expected: str, actual: str) -> bool:
    """True when ``actual`` is accepted for ``expected`` under ``checker``."""
    if checker is Checker.EXACT:
        return _normalize_lines(expected) == _normalize_lines(actual)
    if checker is Checker.TOKENS:
        return expected.split() == actual.split()
    if checker is Checker.FLOAT:
        return _float_tokens_match(expected.split(), actual.split())
    return sorted(_normalize_lines(expected).split("\n")) == sorted(
        _normalize_lines(actual).split("\n")
    )
