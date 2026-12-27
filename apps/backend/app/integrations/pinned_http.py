"""Shared DNS-pinned HTTPS JSON client with short-TTL resolution cache and circuit breaker."""

import asyncio
from collections.abc import Awaitable, Callable
from time import monotonic
from typing import Any
from weakref import WeakKeyDictionary

import httpx

from app.core.config import build_pinned_webhook_target, resolve_public_webhook
from app.core.resilience import CircuitBreaker, read_bounded_json

MAX_RESPONSE_BYTES = 262_144
DNS_CACHE_TTL_SECONDS = 60.0
Resolver = Callable[[str], Awaitable[tuple[str, int, str]]]


class PinnedJsonClient:
    def __init__(
        self,
        timeout: float,
        *,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        dns_ttl_seconds: float = DNS_CACHE_TTL_SECONDS,
    ) -> None:
        self.timeout = timeout
        self.max_response_bytes = max_response_bytes
        self.dns_ttl_seconds = dns_ttl_seconds
        self.breaker = CircuitBreaker()
        self._dns_cache: dict[str, tuple[float, str, int, str]] = {}
        self._clients: WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = (
            WeakKeyDictionary()
        )

    def _client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        client = self._clients.get(loop)
        if client is None or client.is_closed:
            client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout, pool=min(1.5, self.timeout / 2)),
                trust_env=False,
                follow_redirects=False,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
            self._clients[loop] = client
        return client

    async def aclose(self) -> None:
        loop = asyncio.get_running_loop()
        client = self._clients.pop(loop, None)
        if client is not None and not client.is_closed:
            await client.aclose()

    def clear_dns_cache(self) -> None:
        self._dns_cache.clear()

    async def _resolve(self, endpoint: str, resolver: Resolver) -> tuple[str, int, str]:
        now = monotonic()
        cached = self._dns_cache.get(endpoint)
        if cached is not None and cached[0] > now:
            return cached[1], cached[2], cached[3]
        resolved = await resolver(endpoint)
        self._dns_cache[endpoint] = (now + self.dns_ttl_seconds, *resolved)
        return resolved

    async def post_json(
        self,
        endpoint: str,
        body: dict[str, object],
        headers: dict[str, str],
        *,
        resolver: Resolver = resolve_public_webhook,
        client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        active_client = client if client is not None else self._client()
        async with asyncio.timeout(self.timeout):
            host, port, pinned_ip = await self._resolve(endpoint, resolver)
            target_url, host_header = build_pinned_webhook_target(endpoint, host, port, pinned_ip)
            req = active_client.build_request(
                "POST",
                target_url,
                json=body,
                headers={**headers, "Host": host_header},
                extensions={"sni_hostname": host},
            )
            response = await active_client.send(req, stream=True)
            try:
                return await read_bounded_json(response, self.max_response_bytes)
            finally:
                await response.aclose()
