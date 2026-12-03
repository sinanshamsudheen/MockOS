"""interview errors. Class names end in ``Error``; codes are stable API strings (API.md §1)."""

from __future__ import annotations

from mockos.shared.errors import (
    ConflictError,
    ForbiddenError,
    RateLimitedError,
    ServiceUnavailableError,
)


class CapacityFullError(ServiceUnavailableError):
    code = "capacity_full"
    title = "All interview rooms are busy"


class SessionAlreadyActiveError(ConflictError):
    code = "session_already_active"
    title = "You already have an active session"


class AccessExpiredError(ForbiddenError):
    code = "access_expired"
    title = "Your access has expired"


class ProfileRequiredError(ForbiddenError):
    code = "profile_required"
    title = "Complete onboarding first"


class DailyLimitReachedError(RateLimitedError):
    code = "daily_limit_reached"
    title = "Daily session limit reached"


class MaintenanceError(ServiceUnavailableError):
    code = "maintenance"
    title = "Interviews are temporarily unavailable"


class SessionNotLiveError(ConflictError):
    code = "session_not_live"
    title = "Session is not live"


class SessionStateError(ConflictError):
    code = "session_state_conflict"
    title = "Session is not in a state that allows this action"


class ResumeNotAllowedError(ConflictError):
    code = "resume_not_allowed"
    title = "Session cannot be resumed"
