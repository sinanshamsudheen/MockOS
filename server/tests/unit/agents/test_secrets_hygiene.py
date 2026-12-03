"""NFR-SEC-1: the agents module contains no credentials and reads no environment directly."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from mockos.modules.agents import __file__ as agents_init

MODULE_ROOT = Path(agents_init).parent
KEY_SHAPE = re.compile(r"sk-[A-Za-z0-9_-]{16,}")


def _module_sources() -> list[Path]:
    return sorted(MODULE_ROOT.rglob("*.py"))


@pytest.mark.parametrize("path", _module_sources(), ids=lambda p: str(p.relative_to(MODULE_ROOT)))
def test_no_api_key_literals(path: Path) -> None:
    """NFR-SEC-1: no OpenAI-style key literal appears in any agents source file."""
    assert KEY_SHAPE.search(path.read_text(encoding="utf-8")) is None


def test_no_direct_environment_reads() -> None:
    """NFR-SEC-1: configuration arrives via Settings, not os.environ, inside the module."""
    offenders = [
        p.name
        for p in _module_sources()
        if re.search(r"os\.environ|os\.getenv", p.read_text(encoding="utf-8"))
    ]
    assert offenders == []
