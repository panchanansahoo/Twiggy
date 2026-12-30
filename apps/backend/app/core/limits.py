"""Shared, fixed-minute limits for public issuance and authenticated traffic."""

import hmac
import ipaddress
import time
from functools import lru_cache

from fastapi import Request, Response
from sqlalchemy import case, delete
from sqlalchemy.dialects.postgresql import insert
from starlette.middleware.base import RequestResponseEndpoint
from starlette.routing import Match

from app.core.config import Settings
from app.core.errors import RateLimited, error_response
from app.db.session import Database
from app.models.identity import RateWindow


@lru_cache(maxsize=16)
def _trusted_networks(
    cidrs: tuple[str, ...],
) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    return tuple(ipaddress.ip_network(cidr, strict=False) for cidr in cidrs)


def _client_ip(request: Request, settings: Settings) -> str:
    peer = request.client.host if request.client else "unknown"
    if not settings.trusted_proxy_cidrs or peer == "unknown":
        return peer
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    trusted = _trusted_networks(settings.trusted_proxy_cidrs)
    if not any(peer_ip in net for net in trusted):
        return peer
    forwarded = [
        part.strip()
        for header in request.headers.getlist("x-forwarded-for")
        for part in header.split(",")
        if part.strip()
    ]
    for raw in reversed(forwarded):
        try:
            hop = ipaddress.ip_address(raw)
        except ValueError:
            break
        if not any(hop in net for net in trusted):
            return str(hop)
    return peer


async def hit_limit(request: Request, category: str, limit: int) -> int | None:
    settings: Settings = request.app.state.settings
    db: Database = request.app.state.database
    host = _client_ip(request, settings)
    key = hmac.digest(
        settings.jwt_secret.get_secret_value().encode(),
        f"rate:{category}:{host}".encode(),
        "sha256",
    ).hex()
    minute, elapsed = divmod(int(time.time()), 60)
    stmt = insert(RateWindow).values(key=key, window=minute, hits=1)
    count = stmt.on_conflict_do_update(
        index_elements=[RateWindow.key],
        set_={
            "window": minute,
            "hits": case((RateWindow.window == minute, RateWindow.hits + 1), else_=1),
        },
    ).returning(RateWindow.hits)
    # Count failed requests independently of the business transaction.
    async with db.autocommit_sessions() as session:
        hits = (await session.execute(count)).scalar_one()
        if hits == 1:
            await session.execute(delete(RateWindow).where(RateWindow.window < minute - 1))
    return 60 - elapsed if hits > limit else None


async def require_password_limit(request: Request, category: str) -> None:
    settings: Settings = request.app.state.settings
    retry_after = await hit_limit(request, category, settings.auth_limit_per_minute)
    if retry_after is not None:
        raise RateLimited(retry_after)


async def limit_requests(request: Request, call_next: RequestResponseEndpoint) -> Response:
    path = request.url.path.rstrip("/")
    if not (path.startswith("/api/") or path == "/mcp") or request.method == "OPTIONS":
        return await call_next(request)
    if path != "/mcp" and all(
        route.matches(request.scope)[0] == Match.NONE for route in request.app.router.routes
    ):
        return await call_next(request)
    settings: Settings = request.app.state.settings
    category = "api"
    limit = settings.api_limit_per_minute
    if path in (
        "/api/auth/login",
        "/api/auth/signup",
        "/api/auth/refresh",
        "/api/auth/verify-email/request",
        "/api/auth/verify-email/confirm",
        "/api/auth/password-reset/request",
        "/api/auth/password-reset/confirm",
    ):
        category = path
        limit = settings.auth_limit_per_minute
    elif path == "/api/eval/token":
        category = path
        limit = settings.eval_limit_per_minute
    elif path in ("/api/chat", "/api/chat/stream"):
        category = "chat"
        limit = settings.chat_limit_per_minute

    retry_after = await hit_limit(request, category, limit)
    if retry_after is not None:
        return error_response(
            429, "RATE_LIMITED", "Too many requests", {"Retry-After": str(retry_after)}
        )
    return await call_next(request)
