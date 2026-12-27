"""Shared outbound HTTP resilience helpers (zero DB/service/MCP imports)."""

import json
from time import monotonic
from typing import Any

import httpx

CIRCUIT_FAILURE_THRESHOLD = 3
CIRCUIT_COOLDOWN_SECONDS = 30.0


def _is_trip_error(exc: BaseException) -> bool:
    return isinstance(
        exc,
        (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.ReadTimeout,
            httpx.PoolTimeout,
            TimeoutError,
        ),
    ) or (
        isinstance(exc, httpx.HTTPStatusError)
        and exc.response.status_code in {429, 500, 502, 503, 504}
    )


class CircuitBreaker:
    """Closed -> open -> single-flight half-open breaker for outbound HTTP calls."""

    def __init__(
        self,
        threshold: int = CIRCUIT_FAILURE_THRESHOLD,
        cooldown: float = CIRCUIT_COOLDOWN_SECONDS,
    ) -> None:
        self.threshold = threshold
        self.cooldown = cooldown
        self._failures = 0
        self._open_until = 0.0
        self._probing = False

    def is_open(self) -> bool:
        return self._open_until > monotonic()

    def allow_request(self) -> bool:
        now = monotonic()
        if self._open_until > now:
            return False
        if self._open_until > 0.0:
            if self._probing:
                return False
            self._probing = True
        return True

    def release_probe(self) -> None:
        self._probing = False

    def record_success(self) -> None:
        self._failures = 0
        self._open_until = 0.0
        self._probing = False

    def record_failure(self, exc: BaseException) -> None:
        if not _is_trip_error(exc):
            self._probing = False
            return
        self._failures += 1
        self._probing = False
        if self._failures >= self.threshold:
            self._open_until = monotonic() + self.cooldown


async def read_bounded_json(response: httpx.Response, limit: int) -> dict[str, Any]:
    response.raise_for_status()
    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json" and not content_type.endswith("+json"):
        raise ValueError("Unexpected response content type")
    advertised = response.headers.get("content-length")
    if advertised and advertised.isascii() and advertised.isdigit() and int(advertised) > limit:
        raise ValueError("Response too large")
    buffer = bytearray()
    async for chunk in response.aiter_bytes():
        buffer.extend(chunk)
        if len(buffer) > limit:
            raise ValueError("Response too large")
    payload = json.loads(buffer)
    if not isinstance(payload, dict):
        raise ValueError("Invalid JSON object")
    return payload
