"""Turn-scoped authenticated SDK transport. Never derive the URL from inbound headers."""

import asyncio
from contextlib import AsyncExitStack
from types import TracebackType
from typing import Any, Self

import httpx
from anyio import CancelScope
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult
from pydantic import SecretStr
from starlette.types import ASGIApp

_Request = tuple[str, dict[str, Any], asyncio.Future[CallToolResult]]


class MCPClient:
    def __init__(
        self,
        port: int,
        authorization: SecretStr,
        timeout: float,
        *,
        asgi_app: ASGIApp | None = None,
    ):
        self.url = f"http://127.0.0.1:{port}/mcp"
        self.authorization = authorization
        self.timeout = timeout
        self._asgi_app = asgi_app
        self._active = False
        self._session: tuple[asyncio.Queue[_Request | None], asyncio.Task[None]] | None = None

    def _build_http(self) -> httpx.AsyncClient:
        headers = {"Authorization": self.authorization.get_secret_value()}
        if self._asgi_app is not None:
            return httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self._asgi_app, client=("127.0.0.1", 0)),
                headers=headers,
                trust_env=False,
                follow_redirects=False,
                timeout=self.timeout,
            )
        return httpx.AsyncClient(
            headers=headers,
            trust_env=False,
            follow_redirects=False,
            timeout=self.timeout,
        )

    async def __aenter__(self) -> Self:
        self._active = True
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._active = False
        await self._drop_session(cancel=exc_type is not None)

    async def _drop_session(self, *, cancel: bool) -> None:
        state = self._session
        self._session = None
        if state is None:
            return
        queue, worker = state
        if worker.done():
            await asyncio.gather(worker, return_exceptions=True)
            return
        if not cancel and not worker.cancelling():
            queue.put_nowait(None)
            try:
                await asyncio.wait_for(worker, timeout=min(1.0, self.timeout))
                return
            except TimeoutError:
                pass
        worker.cancel()
        with CancelScope(shield=True):
            await asyncio.gather(worker, return_exceptions=True)

    async def _invoke_once(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        async with self._build_http() as http:
            async with streamable_http_client(self.url, http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    handshake = await session.initialize()
                    if handshake.serverInfo.name != "Twiggy Genie":
                        raise ValueError("Unexpected peer")
                    return await session.call_tool(name, arguments)

    async def _serve(self, queue: asyncio.Queue[_Request | None]) -> None:
        # Keep the SDK task group and httpx client inside one owner task so
        # per-call asyncio.timeout() cancellations never corrupt anyio scopes.
        current: asyncio.Future[CallToolResult] | None = None
        try:
            async with AsyncExitStack() as stack:
                http = await stack.enter_async_context(self._build_http())
                read, write, _ = await stack.enter_async_context(
                    streamable_http_client(self.url, http_client=http)
                )
                session = await stack.enter_async_context(ClientSession(read, write))
                handshake = await session.initialize()
                if handshake.serverInfo.name != "Twiggy Genie":
                    raise ValueError("Unexpected peer")
                while (item := await queue.get()) is not None:
                    name, arguments, current = item
                    if current.cancelled():
                        current = None
                        continue
                    result = await session.call_tool(name, arguments)
                    if not current.done():
                        current.set_result(result)
                    current = None
        except BaseException as exc:
            error: BaseException = (
                RuntimeError("MCP session cancelled")
                if isinstance(exc, asyncio.CancelledError)
                else exc
            )
            if current is not None and not current.done():
                current.set_exception(error)
            while not queue.empty():
                pending = queue.get_nowait()
                if pending is not None and not pending[2].done():
                    pending[2].set_exception(error)
            if isinstance(exc, asyncio.CancelledError):
                raise

    async def invoke(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        if not self._active:
            return await self._invoke_once(name, arguments)
        if self._session is None or self._session[1].done() or self._session[1].cancelling():
            await self._drop_session(cancel=False)
            queue: asyncio.Queue[_Request | None] = asyncio.Queue()
            worker = asyncio.create_task(self._serve(queue))
            self._session = (queue, worker)
        else:
            queue, worker = self._session
        future: asyncio.Future[CallToolResult] = asyncio.get_running_loop().create_future()
        queue.put_nowait((name, arguments, future))
        try:
            return await future
        except asyncio.CancelledError:
            if self._session is not None and self._session[1] is worker:
                worker.cancel()
            raise
