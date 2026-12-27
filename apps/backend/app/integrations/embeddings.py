"""Bounded embedding clients (Pinecone Inference and NVIDIA NIM) with circuit breaker."""

import math
from typing import Any, Literal, Protocol

import httpx

from app.core.config import Settings, resolve_public_webhook
from app.core.observability import logger
from app.core.resilience import (
    CIRCUIT_COOLDOWN_SECONDS,
    CIRCUIT_FAILURE_THRESHOLD,
    CircuitBreaker,
    read_bounded_json,
)
from app.integrations.pinned_http import MAX_RESPONSE_BYTES, PinnedJsonClient

__all__ = [
    "CIRCUIT_COOLDOWN_SECONDS",
    "CIRCUIT_FAILURE_THRESHOLD",
    "MAX_RESPONSE_BYTES",
    "CircuitBreaker",
    "InputType",
    "MemoryEmbedder",
    "NvidiaEmbedder",
    "PineconeEmbedder",
    "configured_embedder",
    "read_bounded_json",
    "resolve_public_webhook",
]

InputType = Literal["passage", "query"]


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

    def circuit_open(self) -> bool: ...

    async def embed(self, text: str, *, input_type: InputType) -> list[float] | None: ...

    async def aclose(self) -> None: ...


class _BaseEmbedder:
    provider_label: str
    enabled: bool
    model: str
    dimensions: int

    def __init__(self, timeout: float) -> None:
        self.timeout = timeout
        self._http = PinnedJsonClient(timeout, max_response_bytes=MAX_RESPONSE_BYTES)
        self._breaker = self._http.breaker

    def _client(self) -> httpx.AsyncClient:
        return self._http._client()

    def circuit_open(self) -> bool:
        return self._breaker.is_open()

    async def aclose(self) -> None:
        await self._http.aclose()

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

    async def _request_vector(
        self,
        text: str,
        *,
        endpoint: str,
        body: dict[str, object],
        headers: dict[str, str],
        vector_key: str,
    ) -> list[float] | None:
        cleaned = text.strip()
        if not self.enabled or not cleaned or cleaned == "[credential removed]":
            return None
        if not self._breaker.allow_request():
            return None
        try:
            payload: dict[str, Any] = await self._http.post_json(
                endpoint,
                body,
                headers,
                resolver=resolve_public_webhook,
                client=self._client(),
            )
            data = payload.get("data")
            if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
                raise ValueError("Invalid embeddings payload")
            vector = _validate_vector(data[0].get(vector_key), self.dimensions)
            self._breaker.record_success()
            return vector
        except Exception as exc:
            self._log_failure(exc)
            return None
        finally:
            self._breaker.release_probe()


class NvidiaEmbedder(_BaseEmbedder):
    provider_label = "nvidia"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings.effective_embedding_timeout_seconds)
        self.enabled = (
            settings.memory_embedding_provider == "nvidia"
            and bool(settings.nvidia_api_key.get_secret_value().strip())
            and bool(settings.nvidia_embedding_base_url)
        )
        self._key = settings.nvidia_api_key
        self.base_url = settings.nvidia_embedding_base_url.rstrip("/")
        self.model = settings.nvidia_embedding_model
        self.dimensions = settings.effective_embedding_dimensions

    async def embed(self, text: str, *, input_type: InputType) -> list[float] | None:
        """Return a validated vector, or None when disabled, redacted, or unavailable."""
        cleaned = text.strip()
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
        return await self._request_vector(
            cleaned,
            endpoint=f"{self.base_url}/embeddings",
            body=body,
            headers=headers,
            vector_key="embedding",
        )


class PineconeEmbedder(_BaseEmbedder):
    provider_label = "pinecone_inference"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings.effective_embedding_timeout_seconds)
        self.enabled = (
            settings.memory_embedding_provider == "pinecone"
            and bool(settings.pinecone_api_key.get_secret_value().strip())
            and bool(settings.pinecone_inference_url)
        )
        self._key = settings.pinecone_api_key
        self.endpoint = settings.pinecone_inference_url
        self.api_version = settings.pinecone_api_version
        self.model = settings.pinecone_embedding_model
        self.dimensions = settings.effective_embedding_dimensions

    async def embed(self, text: str, *, input_type: InputType) -> list[float] | None:
        """Return a validated vector from Pinecone Inference (llama-text-embed-v2)."""
        cleaned = text.strip()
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
        return await self._request_vector(
            cleaned,
            endpoint=self.endpoint,
            body=body,
            headers=headers,
            vector_key="values",
        )


def configured_embedder(settings: Settings) -> MemoryEmbedder:
    if settings.memory_embedding_provider == "pinecone":
        return PineconeEmbedder(settings)
    return NvidiaEmbedder(settings)
