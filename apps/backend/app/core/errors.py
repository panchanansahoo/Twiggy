import asyncio
from datetime import UTC, datetime
from http import HTTPStatus

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint

from app.core.config import build_pinned_webhook_target, resolve_public_webhook
from app.core.observability import logger, request_id
from app.guardrails.errors import Code, Denied


class RateLimited(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__("RATE_LIMITED")
        self.retry_after = retry_after


def error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message, "request_id": request_id.get()}},
        status_code=status,
        headers=headers,
    )


_BACKGROUND_TASKS: set[asyncio.Task[None]] = set()


def _report_error(webhook_url: str, error_type: str, req_id: str, version: str) -> None:
    """Best-effort sanitized error hook. Never includes headers, bodies, paths, or secrets."""

    async def send() -> None:
        payload = {
            "service": "twiggy-genie-api",
            "version": version,
            "level": "error",
            "error_type": error_type,
            "request_id": req_id,
            "time": datetime.now(UTC).isoformat(),
        }
        try:
            host, port, pinned_ip = await resolve_public_webhook(webhook_url)
            target_url, host_header = build_pinned_webhook_target(
                webhook_url, host, port, pinned_ip
            )
            async with httpx.AsyncClient(
                timeout=3.0, trust_env=False, follow_redirects=False
            ) as client:
                req = client.build_request(
                    "POST",
                    target_url,
                    json=payload,
                    headers={"Host": host_header},
                    extensions={"sni_hostname": host},
                )
                await client.send(req)
        except Exception:
            pass

    def done(task: asyncio.Task[None]) -> None:
        _BACKGROUND_TASKS.discard(task)
        if not task.cancelled():
            task.exception()

    try:
        task = asyncio.create_task(send())
        _BACKGROUND_TASKS.add(task)
        task.add_done_callback(done)
    except RuntimeError:
        pass


def register_errors(app: FastAPI) -> None:
    @app.exception_handler(Denied)
    async def policy_error(_: Request, exc: Denied) -> JSONResponse:
        return JSONResponse(
            {"error": {**exc.public(), "request_id": request_id.get()}}, status_code=exc.status
        )

    @app.exception_handler(RateLimited)
    async def rate_limit_error(_: Request, exc: RateLimited) -> JSONResponse:
        return error_response(
            429, "RATE_LIMITED", "Too many requests", {"Retry-After": str(exc.retry_after)}
        )

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        try:
            status = HTTPStatus(exc.status_code)
            name, phrase = status.name, status.phrase
        except ValueError:
            name, phrase = f"HTTP_{exc.status_code}", "Request failed"
        return error_response(exc.status_code, name, phrase, dict(exc.headers or {}))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        if request.url.path.startswith("/api/cart") and any(
            e["loc"][-1:] == ("quantity",) for e in exc.errors()
        ):
            return await policy_error(request, Denied(Code.INVALID_QUANTITY))
        return error_response(422, "VALIDATION_ERROR", "Invalid request")

    # Keep unexpected errors inside CORS and request correlation, including on 500s.
    @app.middleware("http")
    async def unexpected_error(request: Request, call_next: RequestResponseEndpoint) -> Response:
        try:
            return await call_next(request)
        except Exception as exc:
            error_type = type(exc).__name__
            logger.error("request.failed", extra={"error_type": error_type})
            settings = getattr(request.app.state, "settings", None)
            hook = settings.error_webhook_url.get_secret_value().strip() if settings else ""
            if hook:
                _report_error(hook, error_type, request_id.get(), request.app.version)
            return error_response(500, "INTERNAL_ERROR", "Internal server error")
