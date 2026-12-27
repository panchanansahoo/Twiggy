import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.observability import logger
from app.db.session import get_read_session

router = APIRouter(tags=["Operations"])


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ready", "not_ready"]
    database: Literal["ok", "unavailable"]


@router.get("/health")
async def health(response: Response) -> Health:
    response.headers["Cache-Control"] = "no-store"
    return Health()


@router.get("/ready", responses={503: {"model": Readiness}})
async def ready(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_read_session)],
) -> Readiness:
    response.headers["Cache-Control"] = "no-store"
    try:
        async with asyncio.timeout(request.app.state.settings.readiness_timeout_seconds):
            result = await session.scalar(text("SELECT 1"))
            if result != 1:
                raise RuntimeError("Unexpected database probe result")
    except Exception as exc:
        # Connection errors can contain hostnames, usernames and other private details.
        logger.warning("database.unavailable", extra={"error_type": type(exc).__name__})
        response.status_code = 503
        return Readiness(status="not_ready", database="unavailable")
    return Readiness(status="ready", database="ok")
