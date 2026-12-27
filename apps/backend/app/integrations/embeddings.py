"""Bounded embedding clients (Pinecone Inference and NVIDIA NIM) with circuit breaker."""

import asyncio
import json
import math
from time import monotonic
from typing import Any, Literal, Protocol
from weakref import WeakKeyDictionary

import httpx

from app.core.config import Settings, build_pinned_webhook_target, resolve_public_webhook
from app.core.observability import logger

MAX_RESPONSE_BYTES = 262_144
CIRCUIT_FAILURE_THRESHOLD = 3
CIRCUIT_COOLDOWN_SECONDS = 30.0
InputType = Literal["passage", "query"]


class CircuitBreaker:
    def __init__(
        self,
        threshold: int = CIRCUIT_FAILURE_THRESHOLD,
        cooldown: float = CIRCUIT_COOLDOWN_SECONDS,
    ) -> None:
        self.threshold = threshold
        self.cooldown = cooldown
        self._failures = 0
        self._open_until = 0.0

    def is_open(self) -> bool:
        return self._open_until > monotonic()

    def record_success(self) -> None:
        self._failures = 0
        self._open_until = 0.0

    def record_failure(self, exc: BaseException) -> None:
        trip = isinstance(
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
        if not trip:
            return
        self._failures += 1
        if self._failures >= self.threshold:
            self._open_until = monotonic() + self.cooldown


async def read_bounded_json(
    response: httpx.Response, limit: int = MAX_RESPONSE_BYTES
) -> dict[str, Any]:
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


def _validate_vector(raw: object, dimensions: int) -> list[float]:
    if not isinstance(raw, list) or len(raw) != dimensions:
        raise ValueError("Embedding dimension mismatch")
    result: list[float] = []
    for value in raw:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError("Embedding element is not numeric")
        num = float(value)
        if not math.isfinite(num):
            raise ValueError("Embedding contains non-finite value")
        result.append(num)
    return result


class MemoryEmbedder(Protocol):
    enabled: bool
    model: str
    dimensions: int

    async def embed(self, text: str, *, input_type: InputType) -> list[float] | None: ...

    async def aclose(self) -> None: ...


class _BaseEmbedder:
    provider_label: str
    enabled: bool
    model: str
    dimensions: int
    timeout: float

    def __init__(self, timeout: float) -> None:
        self.timeout = timeout
        self._breaker = CircuitBreaker()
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

    def _log_failure(self, exc: BaseException) -> None:
        self._breaker.record_failure(exc)
        extra: dict[str, object] = {
            "provider": self.provider_label,
            "error_type": type(exc).__name__,
            "circuit_open": self._breaker.is_open(),
        }
        if isinstance(exc, httpx.HTTPStatusError):
            extra["status"] = exc.response.status_code
        logger.warning("memory.embedding_failed", extra=extra)


class NvidiaEmbedder(_BaseEmbedder):
    provider_label = "nvidia"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings.nvidia_embedding_timeout_seconds)
        self.enabled = (
            settings.memory_embedding_provider == "nvidia"
            and bool(settings.nvidia_api_key.get_secret_value().strip())
            and bool(settings.nvidia_embedding_base_url)
        )
        self._key = settings.nvidia_api_key
        self.base_url = settings.nvidia_embedding_base_url.rstrip("/")
        self.model = settings.nvidia_embedding_model
        self.dimensions = settings.nvidia_embedding_dimensions

    async def embed(self, text: str, *, input_type: InputType) -> list[float] | None:
        """Return a validated vector, or None when disabled, redacted, or unavailable."""
        cleaned = text.strip()
        if not self.enabled or not cleaned or cleaned == "[credential removed]":
            return None
        if self._breaker.is_open():
            return None
        endpoint = f"{self.base_url}/embeddings"
        body: dict[str, object] = {
            "model": self.model,
            "input": [cleaned[:1000]],
            "input_type": input_type,
            "encoding_format": "float",
        }
        if "nv-embedqa-e5-v5" not in self.model:
            body["dimensions"] = self.dimensions
        headers = {
            "Authorization": "Bearer " + self._key.get_secret_value().strip(),
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        client = self._client()
        try:
            async with asyncio.timeout(self.timeout):
                host, port, pinned_ip = await resolve_public_webhook(endpoint)
                target_url, host_header = build_pinned_webhook_target(
                    endpoint, host, port, pinned_ip
                )
                req = client.build_request(
                    "POST",
                    target_url,
                    json=body,
                    headers={**headers, "Host": host_header},
                    extensions={"sni_hostname": host},
                )
                response = await client.send(req, stream=True)
                try:
                    payload = await read_bounded_json(response, MAX_RESPONSE_BYTES)
                finally:
                    await response.aclose()
            data = payload.get("data")
            if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
                raise ValueError("Invalid embeddings payload")
            vector = _validate_vector(data[0].get("embedding"), self.dimensions)
            self._breaker.record_success()
            return vector
        except Exception as exc:
            self._log_failure(exc)
            return None


class PineconeEmbedder(_BaseEmbedder):
    provider_label = "pinecone_inference"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings.nvidia_embedding_timeout_seconds)
        self.enabled = (
            settings.memory_embedding_provider == "pinecone"
            and bool(settings.pinecone_api_key.get_secret_value().strip())
            and bool(settings.pinecone_inference_url)
        )
        self._key = settings.pinecone_api_key
        self.endpoint = settings.pinecone_inference_url
        self.api_version = settings.pinecone_api_version
        self.model = settings.pinecone_embedding_model
        self.dimensions = settings.nvidia_embedding_dimensions

    async def embed(self, text: str, *, input_type: InputType) -> list[float] | None:
        """Return a validated vector from Pinecone Inference (llama-text-embed-v2)."""
        cleaned = text.strip()
        if not self.enabled or not cleaned or cleaned == "[credential removed]":
            return None
        if self._breaker.is_open():
            return None
        body: dict[str, object] = {
            "model": self.model,
            "parameters": {
                "input_type": input_type,
                "truncate": "END",
                "dimension": self.dimensions,
            },
            "inputs": [{"text": cleaned[:1000]}],
        }
        headers = {
            "Api-Key": self._key.get_secret_value().strip(),
            "X-Pinecone-Api-Version": self.api_version,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        client = self._client()
        try:
            async with asyncio.timeout(self.timeout):
                host, port, pinned_ip = await resolve_public_webhook(self.endpoint)
                target_url, host_header = build_pinned_webhook_target(
                    self.endpoint, host, port, pinned_ip
                )
                req = client.build_request(
                    "POST",
                    target_url,
                    json=body,
                    headers={**headers, "Host": host_header},
                    extensions={"sni_hostname": host},
                )
                response = await client.send(req, stream=True)
                try:
                    payload = await read_bounded_json(response, MAX_RESPONSE_BYTES)
                finally:
                    await response.aclose()
            data = payload.get("data")
            if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
                raise ValueError("Invalid embeddings payload")
            vector = _validate_vector(data[0].get("values"), self.dimensions)
            self._breaker.record_success()
            return vector
        except Exception as exc:
            self._log_failure(exc)
            return None


def configured_embedder(settings: Settings) -> MemoryEmbedder:
    if settings.memory_embedding_provider == "pinecone":
        return PineconeEmbedder(settings)
    return NvidiaEmbedder(settings)
