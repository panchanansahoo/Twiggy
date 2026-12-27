"""Pinecone Serverless REST client with HMAC owner isolation and zero PII metadata."""

import asyncio
import hmac
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID
from weakref import WeakKeyDictionary

import httpx

from app.core.config import Settings, build_pinned_webhook_target, resolve_public_webhook
from app.core.observability import logger
from app.integrations.embeddings import CircuitBreaker, read_bounded_json

MAX_RESPONSE_BYTES = 262_144
MAX_DELETE_BATCH = 1000
VectorKind = Literal["memory", "summary"]


@dataclass(frozen=True)
class VectorMatch:
    record_id: UUID
    kind: VectorKind
    score: float


def owner_digest(secret: bytes, owner: UUID) -> str:
    return hmac.digest(secret, b"twiggy/pinecone/v1/" + owner.bytes, "sha256").hex()


class PineconeStore:
    def __init__(self, settings: Settings) -> None:
        self.enabled = (
            settings.memory_vector_store == "pinecone"
            and bool(settings.pinecone_api_key.get_secret_value().strip())
            and bool(settings.pinecone_index_host)
        )
        self._key = settings.pinecone_api_key
        self._secret = settings.jwt_secret.get_secret_value().encode()
        self.host_url = settings.pinecone_index_host.rstrip("/")
        self.namespace = settings.pinecone_namespace
        self.per_user_namespace = settings.pinecone_namespace_per_user
        self.api_version = settings.pinecone_api_version
        self.timeout = settings.pinecone_timeout_seconds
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

    def _owner_hash(self, owner: UUID) -> str:
        return owner_digest(self._secret, owner)

    def _namespace(self, owner: UUID) -> str:
        if self.per_user_namespace:
            return f"{self.namespace}-{self._owner_hash(owner)[:16]}"
        return self.namespace

    def _headers(self) -> dict[str, str]:
        return {
            "Api-Key": self._key.get_secret_value().strip(),
            "X-Pinecone-Api-Version": self.api_version,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    async def _post(self, path: str, body: dict[str, object]) -> dict[str, object]:
        endpoint = f"{self.host_url}{path}"
        client = self._client()
        async with asyncio.timeout(self.timeout):
            host, port, pinned_ip = await resolve_public_webhook(endpoint)
            target_url, host_header = build_pinned_webhook_target(endpoint, host, port, pinned_ip)
            req = client.build_request(
                "POST",
                target_url,
                json=body,
                headers={**self._headers(), "Host": host_header},
                extensions={"sni_hostname": host},
            )
            response = await client.send(req, stream=True)
            try:
                return await read_bounded_json(response, MAX_RESPONSE_BYTES)
            finally:
                await response.aclose()

    def _record_error(self, event: str, exc: BaseException) -> None:
        self._breaker.record_failure(exc)
        extra: dict[str, object] = {
            "provider": "pinecone",
            "error_type": type(exc).__name__,
            "circuit_open": self._breaker.is_open(),
        }
        if isinstance(exc, httpx.HTTPStatusError):
            extra["status"] = exc.response.status_code
        logger.warning(event, extra=extra)

    async def upsert(
        self,
        owner: UUID,
        *,
        kind: VectorKind,
        record_id: UUID,
        values: list[float],
        embedding_model: str,
        updated_ts: int,
        category: str | None = None,
        polarity: str | None = None,
        source: str | None = None,
        meal: str | None = None,
    ) -> bool:
        """Upsert vector with non-PII routing metadata only. Never stores raw text."""
        if not self.enabled or self._breaker.is_open():
            return False
        metadata: dict[str, object] = {
            "owner_hash": self._owner_hash(owner),
            "kind": kind,
            "record_id": str(record_id),
            "embedding_model": embedding_model,
            "updated_ts": updated_ts,
        }
        if category is not None:
            metadata["category"] = category
        if polarity is not None:
            metadata["polarity"] = polarity
        if source is not None:
            metadata["source"] = source
        if meal is not None:
            metadata["meal"] = meal
        prefix = "mem" if kind == "memory" else "sum"
        try:
            await self._post(
                "/vectors/upsert",
                {
                    "namespace": self._namespace(owner),
                    "vectors": [
                        {
                            "id": f"{prefix}:{record_id}",
                            "values": values,
                            "metadata": metadata,
                        }
                    ],
                },
            )
            self._breaker.record_success()
            return True
        except Exception as exc:
            self._record_error("memory.vector_upsert_failed", exc)
            return False

    async def query(
        self,
        owner: UUID,
        *,
        vector: list[float],
        embedding_model: str,
        kind: VectorKind | None = None,
        top_k: int = 12,
        source: str | None = None,
        category: str | None = None,
    ) -> list[VectorMatch]:
        if not self.enabled or self._breaker.is_open():
            return []
        filters: dict[str, object] = {
            "owner_hash": {"$eq": self._owner_hash(owner)},
            "embedding_model": {"$eq": embedding_model},
        }
        if kind is not None:
            filters["kind"] = {"$eq": kind}
        if source is not None:
            filters["source"] = {"$eq": source}
        if category is not None:
            filters["category"] = {"$eq": category}
        try:
            payload = await self._post(
                "/query",
                {
                    "namespace": self._namespace(owner),
                    "vector": vector,
                    "topK": max(1, min(top_k, 50)),
                    "includeMetadata": True,
                    "includeValues": False,
                    "filter": filters,
                },
            )
            self._breaker.record_success()
        except Exception as exc:
            self._record_error("memory.vector_query_failed", exc)
            return []
        raw_matches = payload.get("matches")
        if not isinstance(raw_matches, list):
            return []
        expected_hash = self._owner_hash(owner)
        results: list[VectorMatch] = []
        for entry in raw_matches:
            if not isinstance(entry, dict):
                continue
            meta = entry.get("metadata")
            score = entry.get("score")
            if not isinstance(meta, dict) or meta.get("owner_hash") != expected_hash:
                continue
            if meta.get("embedding_model") != embedding_model:
                continue
            raw_kind = meta.get("kind")
            raw_id = meta.get("record_id")
            if (
                raw_kind not in ("memory", "summary")
                or not isinstance(raw_id, str)
                or not isinstance(score, (int, float))
                or isinstance(score, bool)
            ):
                continue
            try:
                parsed_id = UUID(raw_id)
            except ValueError:
                continue
            results.append(VectorMatch(record_id=parsed_id, kind=raw_kind, score=float(score)))
        return results

    async def delete_ids(self, owner: UUID, ids: Sequence[str]) -> bool:
        if not self.enabled or not ids or self._breaker.is_open():
            return False
        ns = self._namespace(owner)
        try:
            for i in range(0, len(ids), MAX_DELETE_BATCH):
                batch = list(ids[i : i + MAX_DELETE_BATCH])
                await self._post("/vectors/delete", {"namespace": ns, "ids": batch})
            self._breaker.record_success()
            return True
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                self._breaker.record_success()
                return True
            self._record_error("memory.vector_delete_failed", exc)
            return False
        except Exception as exc:
            self._record_error("memory.vector_delete_failed", exc)
            return False

    async def delete_owner(self, owner: UUID, fallback_ids: Sequence[str] = ()) -> bool:
        if not self.enabled or self._breaker.is_open():
            return False
        ns = self._namespace(owner)
        body: dict[str, object]
        if self.per_user_namespace:
            body = {"namespace": ns, "deleteAll": True}
        else:
            body = {"namespace": ns, "filter": {"owner_hash": {"$eq": self._owner_hash(owner)}}}
        try:
            await self._post("/vectors/delete", body)
            self._breaker.record_success()
            return True
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                self._breaker.record_success()
                return True
            if exc.response.status_code == 400 and fallback_ids:
                return await self.delete_ids(owner, fallback_ids)
            self._record_error("memory.vector_delete_owner_failed", exc)
            return False
        except Exception as exc:
            self._record_error("memory.vector_delete_owner_failed", exc)
            return False
