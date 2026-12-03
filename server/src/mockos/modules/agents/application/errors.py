"""Typed agents errors. Provider exceptions never escape the module."""

from __future__ import annotations

from mockos.shared.errors import ServiceUnavailableError


class StructuredOutputError(ServiceUnavailableError):
    """A structured task failed after its validation retries, or the model call failed."""

    code = "structured_output_failed"
    title = "Structured output failed"
