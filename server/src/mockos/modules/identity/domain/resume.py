"""Resume upload rules and prompt-safe text wrapping (pure; no I/O)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mockos.shared.types import JobStatus, UserId

PDF_MAGIC = b"%PDF-"
RESUME_SUMMARY_MAX_CHARS = 800
_CLOSING_OR_OPENING_TAG = re.compile(r"<(/?\s*resume)", re.IGNORECASE)


class ResumeUploadCheck(StrEnum):
    OK = "ok"
    TOO_LARGE = "too_large"
    NOT_PDF = "not_pdf"


class Resume(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    user_id: UserId
    storage_path: str
    parsed: dict[str, object] | None
    parse_status: JobStatus
    created_at: datetime


def resume_storage_path(user_id: UserId, resume_id: UUID) -> str:
    return f"{user_id}/{resume_id}.pdf"


def check_resume_upload(data: bytes, max_bytes: int) -> ResumeUploadCheck:
    if len(data) > max_bytes:
        return ResumeUploadCheck.TOO_LARGE
    if not data.startswith(PDF_MAGIC):
        return ResumeUploadCheck.NOT_PDF
    return ResumeUploadCheck.OK


def wrap_resume_text(text: str) -> str:
    """Wrap candidate text as data; embedded resume tags are neutralised."""
    neutralised = _CLOSING_OR_OPENING_TAG.sub(r"&lt;\1", text)
    return f"<resume>\n{neutralised}\n</resume>"


def build_resume_summary(
    *,
    summary: str | None,
    skills: Sequence[str],
    project_names: Sequence[str],
    companies: Sequence[str],
    max_chars: int = RESUME_SUMMARY_MAX_CHARS,
) -> str | None:
    parts: list[str] = []
    if summary and summary.strip():
        parts.append(summary.strip())
    if skills:
        parts.append("Skills: " + ", ".join(skills))
    if project_names:
        parts.append("Projects: " + ", ".join(project_names))
    if companies:
        parts.append("Experience: " + ", ".join(companies))
    if not parts:
        return None
    return " ".join(parts)[:max_chars]
