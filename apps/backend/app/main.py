import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES
from starlette.routing import Route

from app.agent.provider import FallbackProvider, ToolModel, configured_provider
from app.api import cart, chat, discovery, groups, identity, memories, orders, tracking, trust
from app.api.probes import router
from app.core.config import Settings
from app.core.errors import register_errors
from app.core.limits import limit_requests
from app.core.observability import configure_logging, correlate
from app.core.security import Passwords
from app.db.session import Database
from app.integrations.embeddings import configured_embedder
from app.integrations.vector_store import PineconeStore
from app.mcp_server.transport import AuthenticatedMCP
from app.services.cart import utc_now
from app.workers.orders import scheduler


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    configure_logging(config.log_level)
    database = Database(config)
    mcp = AuthenticatedMCP(config)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            async with (
                mcp.manager.run(),
                scheduler(
                    database.sessions,
                    config,
                    app.state.memory_vectors,
                    app.state.memory_embedder,
                ),
            ):
                yield
        finally:
            if isinstance(app.state.genie_provider, (ToolModel, FallbackProvider)):
                await app.state.genie_provider.aclose()
            await app.state.memory_embedder.aclose()
            await app.state.memory_vectors.aclose()
            await database.close()

    app = FastAPI(title="Twiggy Genie API", version="1.0.0", lifespan=lifespan)
    app.state.settings = config
    app.state.cart_clock = utc_now
    app.state.database = database
    app.state.passwords = Passwords()
    app.state.genie_provider = configured_provider(config)
    app.state.memory_embedder = configured_embedder(config)
    app.state.memory_vectors = PineconeStore(config)
    mcp_port = config.genie_mcp_port
    if (
        "GENIE_MCP_PORT" not in os.environ
        and (env_port := os.environ.get("PORT", "")).isascii()
        and env_port.isdigit()
    ):
        mcp_port = int(env_port)
    app.state.genie_mcp_port = mcp_port
    app.include_router(memories.router)
    app.include_router(chat.router)
    app.include_router(router)
    app.include_router(identity.public)
    app.include_router(identity.private)
    app.include_router(discovery.router)
    app.include_router(cart.read_router)
    app.include_router(cart.router)
    app.include_router(orders.router)
    app.include_router(tracking.read_router)
    app.include_router(tracking.router)
    app.include_router(groups.read_router)
    app.include_router(groups.router)
    app.include_router(trust.router)
    app.router.routes.append(Route("/mcp", endpoint=mcp, name="mcp"))
    app.add_middleware(
        GZipMiddleware,
        minimum_size=1024,
        compresslevel=5,
        exclude_content_types=(*DEFAULT_EXCLUDED_CONTENT_TYPES, "application/x-ndjson"),
    )
    app.middleware("http")(limit_requests)
    register_errors(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=[
            "X-Request-ID",
            "Idempotency-Key",
            "Last-Event-ID",
            "Authorization",
            "Content-Type",
            "MCP-Protocol-Version",
            "Mcp-Session-Id",
        ],
        expose_headers=["X-Request-ID", "Retry-After", "Mcp-Session-Id"],
        allow_credentials=False,
    )
    app.middleware("http")(correlate)
    return app
