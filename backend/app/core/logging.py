import json
import logging
import time
import uuid
from collections import deque
from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import settings

request_id: ContextVar[str] = ContextVar("request_id", default="")
latencies_ms: deque[float] = deque(maxlen=2000)  # recent request durations, shown on the admin page
log = logging.getLogger("http")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if rid := request_id.get():
            out["request_id"] = rid
        out.update(getattr(record, "fields", {}))
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.log_level)
    # httpx logs full URLs, and some provider keys travel in the query string
    for noisy in ("httpx", "httpcore", "uvicorn.access", "yfinance", "apscheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class RequestContextMiddleware:
    """Assigns a request ID, sets security headers and writes one access-log line per request.

    Only method, path, status and duration are logged: never headers, cookies or query strings (the OAuth
    callback carries its code there).
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        rid = uuid.uuid4().hex[:16]
        token = request_id.set(rid)
        scope.setdefault("state", {})["request_id"] = rid
        start, status = time.perf_counter(), 500
        is_docs = scope["path"] in ("/docs", "/openapi.json")

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                extra = {
                    "x-request-id": rid,
                    "x-content-type-options": "nosniff",
                    "referrer-policy": "strict-origin-when-cross-origin",
                    "x-frame-options": "DENY",
                }
                if not is_docs:  # Swagger UI loads its own scripts; /docs is disabled in production
                    extra["content-security-policy"] = "default-src 'none'; frame-ancestors 'none'"
                    extra["cache-control"] = "no-store"
                if settings.is_prod:
                    extra["strict-transport-security"] = "max-age=31536000; includeSubDomains"
                present = {k.lower() for k, _ in message["headers"]}
                message["headers"] = [
                    *message["headers"],
                    *((k.encode(), v.encode()) for k, v in extra.items() if k.encode() not in present),
                ]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            ms = (time.perf_counter() - start) * 1000
            latencies_ms.append(ms)
            log.info(
                "request",
                extra={
                    "fields": {
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status,
                        "ms": round(ms, 1),
                    }
                },
            )
            request_id.reset(token)
