"""LLM injection block (CODE_EXECUTION.md §4). Failing test NAMES only, never I/O."""

from __future__ import annotations

import re

from mockos.modules.code_exec.domain.models import CaseVerdict, EvaluationReport, ScaleBucket
from mockos.shared.types import SubmissionKind, SubmissionStatus

_BUCKET_LABEL = {
    ScaleBucket.LINEAR: "roughly linear",
    ScaleBucket.N_LOG_N: "roughly n log n",
    ScaleBucket.QUADRATIC: "roughly quadratic or worse",
}
_MAX_FIELD_LEN = 60
_TAG_CHARS = re.compile(r"[<>]")


def _clean(text: str) -> str:
    """Single line, no angle brackets (cannot close the block), bounded length."""
    flat = " ".join(_TAG_CHARS.sub("", text).split())
    return flat[:_MAX_FIELD_LEN]


def render_code_result(
    report: EvaluationReport,
    *,
    claimed_complexity: str | None,
    has_scale_tests: bool,
) -> str:
    label = "hidden" if report.kind is SubmissionKind.SUBMIT else "sample"
    by_name = {t.name: t for t in report.tests}

    failing_parts: list[str] = []
    for name in report.failing:
        test = by_name.get(name)
        verdict = test.verdict if test is not None else CaseVerdict.WRONG_ANSWER
        part = f"{name} ({verdict.value}"
        if verdict is CaseVerdict.RUNTIME_ERROR and test is not None and test.error_type:
            part += f": {_clean(test.error_type)}"
        failing_parts.append(part + ")")
    failing = ", ".join(failing_parts) if failing_parts else "none"

    claimed = _clean(claimed_complexity) if claimed_complexity else "unknown"

    lines = [
        "<code_result>",
        f"CODE_RESULT: {report.passed}/{report.total} {label} tests passed.",
        f"FAILING: {failing}",
        f"STUDENT_CLAIMED_COMPLEXITY: {claimed}",
    ]
    if has_scale_tests:
        lines.append(_scaling_line(report))
    errors = "none" if report.status is SubmissionStatus.OK else report.status.value
    lines.append(f"COMPILE_OR_RUNTIME_ERRORS: {errors}")
    lines.append("</code_result>")
    return "\n".join(lines)


def _scaling_line(report: EvaluationReport) -> str:
    fit = report.scaling
    if fit is None or fit.bucket is None:
        return "OBSERVED_SCALING: insufficient data"
    points = ", ".join(
        f"n=1e{p.size_class}: " + ("timeout" if p.timed_out else f"{round(p.time_ms)} ms")
        for p in fit.points
    )
    prefix = "at least " if fit.lower_bound else ""
    return f"OBSERVED_SCALING: {prefix}{_BUCKET_LABEL[fit.bucket]} ({points})"
