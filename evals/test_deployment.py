"""Only the idempotent readiness probe may retry on startup."""

import httpx
import pytest
from scripts.verify_deployment import CheckError, wait_ready


async def test_waking_api():
    responses = iter(
        [
            httpx.Response(503),
            httpx.Response(200, text="starting"),
            httpx.Response(200, json={"status": "ready", "database": "ok"}),
        ]
    )

    def handle(request):
        assert request.method == "GET" and request.url.path == "/ready"
        return next(responses)

    async with httpx.AsyncClient(
        base_url="https://example.test", transport=httpx.MockTransport(handle)
    ) as client:
        await wait_ready(client, delay=0)
    assert next(responses, None) is None


async def test_refuse_unready_database():
    def handle(request):
        return httpx.Response(200, json={"status": "ready", "database": "unavailable"})

    async with httpx.AsyncClient(
        base_url="https://example.test", transport=httpx.MockTransport(handle)
    ) as client:
        with pytest.raises(CheckError, match="did not become ready"):
            await wait_ready(client, delay=0)
