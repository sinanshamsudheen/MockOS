"""FR-CODE-5, NFR-LAT-5: output truncation and per-session run spacing."""

from uuid import UUID

from mockos.modules.code_exec.domain.output import sanitize, truncate_bytes
from mockos.modules.code_exec.domain.ratelimit import SessionRunLimiter

SESSION = UUID(int=1)
OTHER = UUID(int=2)


def test_truncate_keeps_short_text_unchanged() -> None:
    assert truncate_bytes("hello", 4096) == "hello"


def test_truncate_respects_byte_limit_and_is_utf8_safe() -> None:
    """NFR-LAT-5: returned output never exceeds CODE_OUTPUT_TRUNCATE_BYTES."""
    text = "é" * 5000  # 2 bytes per char
    out = truncate_bytes(text, 4096)
    assert len(out.encode("utf-8")) <= 4096
    assert out.endswith("...[truncated]")
    out.encode("utf-8")  # no broken code points


def test_sanitize_drops_nul_bytes() -> None:
    assert sanitize("a\x00b") == "ab"
    assert truncate_bytes("x\x00y", 100) == "xy"


def test_rate_limit_allows_one_attempt_per_interval() -> None:
    """FR-CODE-5: at most one run/submit per CODE_MIN_INTERVAL_S per session."""
    limiter = SessionRunLimiter(min_interval_ms=2000)
    assert limiter.try_acquire(SESSION, now_ms=10_000) is None
    assert limiter.try_acquire(SESSION, now_ms=11_500) == 500
    assert limiter.try_acquire(SESSION, now_ms=12_000) is None


def test_rate_limit_is_per_session() -> None:
    limiter = SessionRunLimiter(min_interval_ms=2000)
    assert limiter.try_acquire(SESSION, now_ms=0) is None
    assert limiter.try_acquire(OTHER, now_ms=0) is None


def test_rejected_attempts_do_not_extend_the_window() -> None:
    limiter = SessionRunLimiter(min_interval_ms=2000)
    assert limiter.try_acquire(SESSION, now_ms=0) is None
    assert limiter.try_acquire(SESSION, now_ms=1000) == 1000
    assert limiter.try_acquire(SESSION, now_ms=2000) is None
