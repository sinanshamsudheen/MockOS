"""API rate limiting via slowapi (SECURITY.md §3). Keyed per user when a bearer token is
present (unverified ``sub`` is fine as a *bucket key*; auth is enforced separately), else
per client IP.
"""

from __future__ import annotations

import jwt
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from mockos.shared.errors import RateLimitedError, problem_response


def rate_limit_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        try:
            sub = jwt.decode(auth[7:], options={"verify_signature": False}).get("sub")
            if sub:
                return f"user:{sub}"
        except jwt.PyJWTError:
            pass
    return f"ip:{get_remote_address(request)}"


limiter = Limiter(key_func=rate_limit_key, headers_enabled=False)


async def _rate_limited_handler(_: Request, exc: Exception) -> JSONResponse:
    detail = str(getattr(exc, "detail", "")) or None
    return problem_response(RateLimitedError(detail, retry_after_s=60).to_problem())


def install_rate_limiting(app: FastAPI, *, enabled: bool = True) -> None:
    limiter.enabled = enabled
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limited_handler)
