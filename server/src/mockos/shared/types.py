"""Shared IDs and enums used across modules.

Domain layers may import this module. Keep it framework-free (stdlib + pydantic only).
Enum values match the Postgres enums created by the baseline migration.
"""

from __future__ import annotations

from enum import StrEnum
from typing import NewType
from uuid import UUID

import uuid_utils

UserId = NewType("UserId", UUID)
SessionId = NewType("SessionId", UUID)


def new_id() -> UUID:
    """Return a time-ordered UUIDv7 as a stdlib ``UUID``."""
    return UUID(bytes=uuid_utils.uuid7().bytes)


class Branch(StrEnum):
    CS = "cs"
    ECE = "ece"
    MECH = "mech"
    OTHER = "other"


class InterviewMode(StrEnum):
    FULL_PANEL = "full_panel"
    FOCUS = "focus"
    COMPANY = "company"
    BRANCH = "branch"
    BLITZ = "blitz"


class FocusTopic(StrEnum):
    DSA = "dsa"
    HR = "hr"
    SYSTEM_DESIGN = "system_design"


class SessionStatus(StrEnum):
    CREATED = "created"
    ACTIVE = "active"
    ENDED = "ended"
    INTERRUPTED = "interrupted"
    FAILED = "failed"


class Phase(StrEnum):
    INTRO = "intro"
    APTITUDE = "aptitude"
    DSA = "dsa"
    CODING = "coding"
    SYSTEM_DESIGN = "system_design"
    CORE = "core"
    HR = "hr"
    CLOSING = "closing"


class AgentId(StrEnum):
    """Speaking agents. The Silent Evaluator is not a speaker (see ``ThoughtAgent``)."""

    TECHNICAL = "technical"
    HR = "hr"
    STRESS = "stress"


class ThoughtAgent(StrEnum):
    TECHNICAL = "technical"
    HR = "hr"
    STRESS = "stress"
    EVALUATOR = "evaluator"


class Speaker(StrEnum):
    CANDIDATE = "candidate"
    TECHNICAL = "technical"
    HR = "hr"
    STRESS = "stress"


class Pose(StrEnum):
    IDLE = "idle"
    THINKING = "thinking"
    SKEPTICAL = "skeptical"
    IMPRESSED = "impressed"
    AGGRESSIVE = "aggressive"
    ENGAGED = "engaged"
    CONCERNED = "concerned"


class AnswerColor(StrEnum):
    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    READY = "ready"
    FAILED = "failed"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class SubmissionKind(StrEnum):
    RUN = "run"
    SUBMIT = "submit"


class SubmissionStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    OK = "ok"
    COMPILE_ERROR = "compile_error"
    RUNTIME_ERROR = "runtime_error"
    TIMEOUT = "timeout"
    EXECUTION_FAILED = "execution_failed"


class Language(StrEnum):
    PYTHON = "python"
    JAVA = "java"
    CPP = "cpp"
    C = "c"
    JAVASCRIPT = "javascript"
    GO = "go"


class ContributionStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"


class SourceKind(StrEnum):
    CURATED = "curated"
    SESSION = "session"
    CONTRIBUTION = "contribution"


class EndReason(StrEnum):
    TIME_LIMIT = "time_limit"
    USER = "user"
    ERROR = "error"
