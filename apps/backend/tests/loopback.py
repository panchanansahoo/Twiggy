"""Serve the actual ASGI app on a pre-bound ephemeral loopback socket."""

import asyncio
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

import uvicorn
from fastapi import FastAPI


@asynccontextmanager
async def running_api(api: FastAPI, *, lifespan: Literal["off", "on"] = "on") -> AsyncIterator[str]:
    config = uvicorn.Config(
        api, log_config=None, access_log=False, lifespan=lifespan, timeout_graceful_shutdown=2
    )
    app = uvicorn.Server(config)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        task = asyncio.create_task(app.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(8):
                for _attempt in range(500):
                    if app.started:
                        break
                    if task.done():
                        await task
                    await asyncio.sleep(0.01)
            assert app.started
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            app.should_exit = True
            await task
