import asyncio
from datetime import UTC, datetime
from http import HTTPStatus

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint

from app.core.observability import logger, request_id
from app.guardrails.errors import Code, Denied


def error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message, "request_id": request_id.get()}},
        status_code=status,
        headers=headers,
    )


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
            async with httpx.AsyncClient(timeout=3.0, trust_env=False) as client:
                await client.post(webhook_url, json=payload)
        except Exception:
            pass

    try:
        task = asyncio.create_task(send())
        task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
    except RuntimeError:
        pass


def register_errors(app: FastAPI) -> None:
    @app.exception_handler(Denied)
    async def policy_error(_: Request, exc: Denied) -> JSONResponse:
        return JSONResponse(
            {"error": {**exc.public(), "request_id": request_id.get()}}, status_code=exc.status
        )

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        status = HTTPStatus(exc.status_code)
        return error_response(status, status.name, status.phrase, dict(exc.headers or {}))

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
