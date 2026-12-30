"""Self-contained MCP App resource (ui://twiggy/checkout) for trusted in-host checkout."""

from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import Request
from mcp import McpError, types
from mcp.server.lowlevel import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from pydantic import AnyUrl

CHECKOUT_APP_URI = "ui://twiggy/checkout"
CHECKOUT_APP_MIME = "text/html;profile=mcp-app"
CHECKOUT_APP_VERSION = "2026-01-26"
CHECKOUT_APP_META: dict[str, Any] = {
    "ui": {
        "csp": {"connectDomains": [], "resourceDomains": []},
        "prefersBorder": True,
    }
}
_HTML_PATH = Path(__file__).with_name("checkout_app.html")


@lru_cache(maxsize=1)
def render_checkout_html() -> str:
    return _HTML_PATH.read_text(encoding="utf-8")


def register_checkout_resource(server: Server[Any, Request]) -> None:
    async def list_resources() -> list[types.Resource]:
        return [
            types.Resource(
                uri=AnyUrl(CHECKOUT_APP_URI),
                name="twiggy-checkout",
                title="Twiggy Checkout",
                description=(
                    "Interactive review and two-stage approval view for Twiggy Genie orders. "
                    "Keeps confirmation IDs, challenge IDs, and delivery addresses outside model "
                    "context."
                ),
                mimeType=CHECKOUT_APP_MIME,
                _meta=CHECKOUT_APP_META,
            )
        ]

    async def read_resource(uri: AnyUrl) -> list[ReadResourceContents]:
        if str(uri) != CHECKOUT_APP_URI:
            raise McpError(types.ErrorData(code=-32002, message="Resource not found"))
        return [
            ReadResourceContents(
                content=render_checkout_html(),
                mime_type=CHECKOUT_APP_MIME,
                meta=CHECKOUT_APP_META,
            )
        ]

    server.list_resources()(list_resources)  # type: ignore[no-untyped-call]
    server.read_resource()(read_resource)  # type: ignore[no-untyped-call]
