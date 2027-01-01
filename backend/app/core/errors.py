import logging
import time

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException

from app.core.rate_limit import limiter

log = logging.getLogger("errors")
CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
    429: "rate_limited",
    502: "upstream_error",
    503: "unavailable",
}


def _body(request: Request, status: int, message: str, headers: dict | None = None) -> JSONResponse:
    error = {
        "code": CODES.get(status, "error"),
        "message": message,
        "request_id": getattr(request.state, "request_id", ""),
    }
    return JSONResponse({"error": error}, status_code=status, headers=headers)


def _seconds_to_reset(request: Request) -> int:
    try:
        item, keys = request.state.view_rate_limit
        return max(1, int(limiter.limiter.get_window_stats(item, *keys).reset_time - time.time()) + 1)
    except Exception:
        return 60


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return _body(request, exc.status_code, str(exc.detail), dict(exc.headers or {}))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        parts = [f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors()]
        return _body(request, 422, "; ".join(parts) or "Invalid request")

    @app.exception_handler(RateLimitExceeded)
    def rate_limited(request: Request, exc: RateLimitExceeded):  # slowapi's middleware needs this sync
        wait = _seconds_to_reset(request)
        return _body(request, 429, f"Too many requests. Try again in {wait} s.", {"Retry-After": str(wait)})

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        log.error("unhandled error", exc_info=exc)
        return _body(request, 500, "Something went wrong")
