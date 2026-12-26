from http import HTTPStatus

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
            logger.error("request.failed", extra={"error_type": type(exc).__name__})
            return error_response(500, "INTERNAL_ERROR", "Internal server error")
