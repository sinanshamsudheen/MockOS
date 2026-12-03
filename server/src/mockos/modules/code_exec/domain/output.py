"""Output hygiene: NUL stripping, UTF-8 byte truncation, exception-name extraction."""

from __future__ import annotations

import re

_TRUNCATION_MARKER = "\n...[truncated]"
_EXCEPTION_NAME = re.compile(r"\b([A-Za-z_][A-Za-z0-9_$]*(?:Error|Exception))\b")
_MAX_NAME_LEN = 60


def sanitize(text: str) -> str:
    """Postgres text and JSONB reject NUL bytes, so they are dropped everywhere."""
    return text.replace("\x00", "")


def truncate_bytes(text: str, limit_bytes: int) -> str:
    """Cut ``text`` so its UTF-8 encoding is at most ``limit_bytes`` (marker included)."""
    data = sanitize(text).encode("utf-8")
    if len(data) <= limit_bytes:
        return data.decode("utf-8")
    marker = _TRUNCATION_MARKER.encode("utf-8")
    keep = max(0, limit_bytes - len(marker))
    return data[:keep].decode("utf-8", errors="ignore") + _TRUNCATION_MARKER


def exception_name(stderr: str) -> str | None:
    """Last ``*Error``/``*Exception`` identifier in stderr: class name only, never the message."""
    matches = _EXCEPTION_NAME.findall(stderr)
    if not matches:
        return None
    return matches[-1][:_MAX_NAME_LEN]
