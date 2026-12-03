"""Domain-level failure signals (not HTTP errors; the service maps them)."""


class SandboxUnavailableError(Exception):
    """Piston was unreachable, timed out at the transport level, or returned a non-2xx."""


class SeedValidationError(ValueError):
    """A problem seed violates the format rules (CODE_EXECUTION.md §2)."""
