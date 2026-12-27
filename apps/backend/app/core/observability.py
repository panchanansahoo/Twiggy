import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from fastapi import Request, Response
from starlette.middleware.base import RequestResponseEndpoint

request_id: ContextVar[str] = ContextVar("request_id", default="-")
logger = logging.getLogger("twiggy")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
            "request_id": request_id.get(),
        }
        for key in (
            "method",
            "route",
            "status",
            "duration_ms",
            "error_type",
            "provider",
            "circuit_open",
            "tool_name",
            "outcome_code",
            "rate_windows",
            "auth_sessions",
            "eval_users",
            "account_tokens",
            "synced_vectors",
        ):
            if hasattr(record, key):
                data[key] = getattr(record, key)
        return json.dumps(data, separators=(",", ":"))


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(level)
    # The SDK may include untrusted headers and RPC parameters in diagnostics.
    # Forward only the severity. Request correlation and status come from ASGI.
    sdk = logging.getLogger("mcp")
    sdk.propagate = False
    sdk.handlers = [ProtocolLogHandler()]
    sdk.setLevel(logging.WARNING)


class ProtocolLogHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        logger.log(record.levelno, "mcp.diagnostic")


async def correlate(request: Request, call_next: RequestResponseEndpoint) -> Response:
    supplied = request.headers.get("x-request-id", "")
    identifier = supplied if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", supplied) else uuid4().hex
    token = request_id.set(identifier)
    start = perf_counter()
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = identifier
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        forwarded_https = request.headers.get("x-forwarded-proto", "").lower() == "https"
        if request.url.scheme == "https" or (
            forwarded_https
            and getattr(request.app.state, "settings", None) is not None
            and request.app.state.settings.app_env == "production"
        ):
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.url.path.startswith(("/api/", "/mcp")):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; frame-ancestors 'none'"
            )
        route = getattr(request.scope.get("route"), "path", None)
        if route is None and request.url.path == "/mcp":
            route = "/mcp"
        logger.info(
            "request.completed",
            extra={
                "method": request.method,
                "route": route or "unmatched",
                "status": response.status_code,
                "duration_ms": round((perf_counter() - start) * 1000, 2),
            },
        )
        return response
    finally:
        request_id.reset(token)
