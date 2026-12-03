"""corpus application errors (mapped to problem+json by shared.errors)."""

from __future__ import annotations

from mockos.shared.errors import ConflictError, InvalidRequestError, NotFoundError


class UnknownCompanyError(InvalidRequestError):
    code = "unknown_company"
    title = "Unknown company"


class InvalidCursorError(InvalidRequestError):
    code = "invalid_cursor"
    title = "Invalid cursor"


class QuestionNotFoundError(NotFoundError):
    code = "question_not_found"
    title = "Question not found"


class ContributionNotFoundError(NotFoundError):
    code = "contribution_not_found"
    title = "Contribution not found"


class ContributionNotReviewableError(ConflictError):
    code = "contribution_not_reviewable"
    title = "Contribution is not awaiting review"
