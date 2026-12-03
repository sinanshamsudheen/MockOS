"""Base error types and RFC 9457 problem-details handlers.

Modules raise subclasses of ``AppError`` (typed, with a stable ``code``); the handlers
registered by ``install_error_handlers`` map them to problem+json responses.
"""

from __future__ import annotations

import logging
from typing import ClassVar

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

ERROR_TYPE_BASE = "https://mockos.dev/errors/"
PROBLEM_JSON = "application/problem+json"


class Problem(BaseModel):
    """RFC 9457 problem details body. ``code`` is the stable machine-readable string."""

    model_config = ConfigDict(frozen=True)

    type: str
    title: str
    status: int
    code: str
    detail: str | None = None
    retry_after_s: int | None = None


class AppError(Exception):
    status: ClassVar[int] = 500
    code: ClassVar[str] = "internal_error"
    title: ClassVar[str] = "Internal error"

    def __init__(self, detail: str | None = None, *, retry_after_s: int | None = None) -> None:
        super().__init__(detail or self.title)
        self.detail = detail
        self.retry_after_s = retry_after_s

    def to_problem(self) -> Problem:
        return Problem(
            type=ERROR_TYPE_BASE + self.code,
            title=self.title,
            status=self.status,
            code=self.code,
            detail=self.detail,
            retry_after_s=self.retry_after_s,
        )


class NotFoundError(AppError):
    status = 404
    code = "not_found"
    title = "Not found"


class UnauthorizedError(AppError):
    status = 401
    code = "unauthorized"
    title = "Authentication required"


class ForbiddenError(AppError):
    status = 403
    code = "forbidden"
    title = "ForbiddenError"


class ConflictError(AppError):
    status = 409
    code = "conflict"
    title = "ConflictError"


class InvalidRequestError(AppError):
    status = 422
    code = "invalid_request"
    title = "Invalid request"


class PayloadTooLargeError(AppError):
    status = 413
    code = "payload_too_large"
    title = "Payload too large"


class RateLimitedError(AppError):
    status = 429
    code = "rate_limited"
    title = "Too many requests"


class ServiceUnavailableError(AppError):
    status = 503
    code = "service_unavailable"
    title = "Service unavailable"


class NotImplementedYetError(AppError):
    status = 501
    code = "not_implemented"
    title = "Not implemented"


def problem_response(problem: Problem) -> JSONResponse:
    headers: dict[str, str] = {}
    if problem.retry_after_s is not None:
        headers["Retry-After"] = str(problem.retry_after_s)
    return JSONResponse(
        problem.model_dump(exclude_none=True),
        status_code=problem.status,
        media_type=PROBLEM_JSON,
        headers=headers,
    )


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 - registered only for AppError
    if exc.status >= 500:
        logger.error("app error %s: %s", exc.code, exc.detail)
    return problem_response(exc.to_problem())


async def _http_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed"}
    c = code.get(exc.status_code, "http_error")
    return problem_response(
        Problem(
            type=ERROR_TYPE_BASE + c,
            title=str(exc.detail),
            status=exc.status_code,
            code=c,
        )
    )


async def _validation_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    first = exc.errors()[0] if exc.errors() else {}
    loc = ".".join(str(p) for p in first.get("loc", ()))
    return problem_response(
        Problem(
            type=ERROR_TYPE_BASE + "invalid_request",
            title="Invalid request",
            status=422,
            code="invalid_request",
            detail=f"{loc}: {first.get('msg', 'invalid')}" if loc else None,
        )
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)


#: Reusable OpenAPI ``responses`` entry so every route documents problem+json errors.
def problem_responses(*statuses: int) -> dict[int | str, dict[str, object]]:
    return {
        s: {"model": Problem, "content": {PROBLEM_JSON: {}}, "description": "Problem details"}
        for s in statuses
    }
