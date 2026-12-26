"""A new authenticated SDK transport per attempt. Never derive the URL from inbound headers."""

from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult
from pydantic import SecretStr


class MCPClient:
    def __init__(self, port: int, authorization: SecretStr, timeout: float):
        self.url = f"http://127.0.0.1:{port}/mcp"
        self.authorization = authorization
        self.timeout = timeout

    async def invoke(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        async with httpx.AsyncClient(
            headers={"Authorization": self.authorization.get_secret_value()},
            trust_env=False,
            follow_redirects=False,
            timeout=self.timeout,
        ) as http:
            async with streamable_http_client(self.url, http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    handshake = await session.initialize()
                    if handshake.serverInfo.name != "Twiggy Genie":
                        raise ValueError("Unexpected peer")
                    return await session.call_tool(name, arguments)
