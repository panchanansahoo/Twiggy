"""Unit tests for NVIDIA NIM embeddings and Pinecone Serverless REST clients (zero network)."""

import json
from typing import Any
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.integrations import embeddings as emb_mod
from app.integrations import vector_store as vec_mod


def _settings(**extra: Any) -> Settings:
    values: dict[str, Any] = {
        "_env_file": None,
        "app_env": "test",
        "postgres_password": SecretStr("test-only"),
        "jwt_secret": SecretStr("test-signing-key-only-for-unit-tests"),
        "memory_embedding_provider": "nvidia",
        "nvidia_api_key": SecretStr("nvapi-test-key"),
        "nvidia_embedding_dimensions": 384,
        "memory_vector_store": "pinecone",
        "pinecone_api_key": SecretStr("pcsk-test-key"),
        "pinecone_index_host": "https://twiggy-test.svc.us-east-1.pinecone.io",
        "pinecone_namespace": "twiggy-test",
    }
    values.update(extra)
    return Settings(**values)


async def test_nvidia_embedder_input_type_dimension_and_redaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[dict[str, Any]] = []

    async def fake_dns(url: str) -> tuple[str, int, str]:
        return ("integrate.api.nvidia.com", 443, "93.184.216.34")

    monkeypatch.setattr(emb_mod, "resolve_public_webhook", fake_dns)
    embedder = emb_mod.NvidiaEmbedder(_settings())

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer nvapi-test-key"
        assert request.headers["host"] == "integrate.api.nvidia.com"
        payload = json.loads(request.content)
        seen.append(payload)
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"data": [{"embedding": [0.1] * 384}]},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(embedder, "_client", lambda: client)

    passage = await embedder.embed("Likes South Indian", input_type="passage")
    query = await embedder.embed("breakfast dosa", input_type="query")
    assert passage and len(passage) == 384
    assert query and len(query) == 384
    assert [p["input_type"] for p in seen] == ["passage", "query"]
    assert all(p["dimensions"] == 384 for p in seen)

    # Redacted credentials never trigger outbound API calls.
    before = len(seen)
    assert await embedder.embed("[credential removed]", input_type="passage") is None
    assert len(seen) == before

    # Dimension mismatch returns None cleanly instead of raising.
    def bad_dim(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"data": [{"embedding": [0.1] * 10}]},
        )

    bad_client = httpx.AsyncClient(transport=httpx.MockTransport(bad_dim))
    monkeypatch.setattr(embedder, "_client", lambda: bad_client)
    assert await embedder.embed("test", input_type="query") is None
    await client.aclose()
    await bad_client.aclose()


async def test_pinecone_store_owner_hash_zero_pii_and_filtering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    async def fake_dns(url: str) -> tuple[str, int, str]:
        return ("twiggy-test.svc.us-east-1.pinecone.io", 443, "93.184.216.34")

    monkeypatch.setattr(vec_mod, "resolve_public_webhook", fake_dns)
    store = vec_mod.PineconeStore(_settings())
    owner_a = uuid4()
    owner_b = uuid4()
    rec_a = uuid4()
    rec_b = uuid4()
    hash_a = vec_mod.owner_digest(b"test-signing-key-only-for-unit-tests", owner_a)
    hash_b = vec_mod.owner_digest(b"test-signing-key-only-for-unit-tests", owner_b)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-key"] == "pcsk-test-key"
        assert request.headers["x-pinecone-api-version"] == "2025-10"
        body = json.loads(request.content)
        calls.append((request.url.path, body))
        if request.url.path == "/query":
            # Include a poisoned foreign owner record to verify client-side check too.
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                json={
                    "matches": [
                        {
                            "id": f"mem:{rec_a}",
                            "score": 0.91,
                            "metadata": {
                                "owner_hash": hash_a,
                                "kind": "memory",
                                "record_id": str(rec_a),
                                "embedding_model": "nvidia/llama-3.2-nv-embedqa-1b-v2",
                            },
                        },
                        {
                            "id": f"mem:{rec_b}",
                            "score": 0.99,
                            "metadata": {
                                "owner_hash": hash_b,
                                "kind": "memory",
                                "record_id": str(rec_b),
                                "embedding_model": "nvidia/llama-3.2-nv-embedqa-1b-v2",
                            },
                        },
                    ]
                },
            )
        return httpx.Response(200, headers={"content-type": "application/json"}, json={})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(store, "_client", lambda: client)

    ok = await store.upsert(
        owner_a,
        kind="memory",
        record_id=rec_a,
        values=[0.2] * 384,
        embedding_model="nvidia/llama-3.2-nv-embedqa-1b-v2",
        updated_ts=1766852000,
        category="like",
        polarity="positive",
        source="explicit",
        meal=None,
    )
    assert ok is True
    upsert_body = calls[0][1]
    assert upsert_body["namespace"] == "twiggy-test"
    meta = upsert_body["vectors"][0]["metadata"]
    assert meta["owner_hash"] == hash_a
    assert str(owner_a) not in json.dumps(meta)
    assert "display_text" not in meta and "meal" not in meta

    hits = await store.query(
        owner_a,
        vector=[0.2] * 384,
        embedding_model="nvidia/llama-3.2-nv-embedqa-1b-v2",
        kind="memory",
    )
    assert [h.record_id for h in hits] == [rec_a]
    assert calls[1][1]["filter"]["owner_hash"] == {"$eq": hash_a}

    assert await store.delete_ids(owner_a, [f"mem:{rec_a}"]) is True
    assert calls[2][1] == {"namespace": "twiggy-test", "ids": [f"mem:{rec_a}"]}

    assert await store.delete_owner(owner_a) is True
    assert calls[3][1] == {"namespace": "twiggy-test", "filter": {"owner_hash": {"$eq": hash_a}}}

    # Fresh Serverless namespaces return 404 on delete before first upsert — treat as idempotent.
    def not_found(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            headers={"content-type": "application/json"},
            json={"code": 5, "message": "Namespace not found"},
        )

    nf_client = httpx.AsyncClient(transport=httpx.MockTransport(not_found))
    monkeypatch.setattr(store, "_client", lambda: nf_client)
    assert await store.delete_owner(owner_a) is True
    assert await store.delete_ids(owner_a, [f"mem:{rec_a}"]) is True
    await nf_client.aclose()
    await client.aclose()


async def test_circuit_breaker_opens_on_repeated_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_dns(url: str) -> tuple[str, int, str]:
        return ("integrate.api.nvidia.com", 443, "93.184.216.34")

    monkeypatch.setattr(emb_mod, "resolve_public_webhook", fake_dns)
    embedder = emb_mod.NvidiaEmbedder(_settings())
    hits = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal hits
        hits += 1
        return httpx.Response(503, headers={"content-type": "application/json"}, json={})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(embedder, "_client", lambda: client)
    for _ in range(5):
        assert await embedder.embed("dosa", input_type="query") is None
    assert hits == 3
    await client.aclose()


async def test_pinecone_embedder_input_type_dimension_and_redaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[dict[str, Any]] = []

    async def fake_dns(url: str) -> tuple[str, int, str]:
        return ("api.pinecone.io", 443, "93.184.216.34")

    monkeypatch.setattr(emb_mod, "resolve_public_webhook", fake_dns)
    cfg = _settings(memory_embedding_provider="pinecone")
    embedder = emb_mod.configured_embedder(cfg)
    assert isinstance(embedder, emb_mod.PineconeEmbedder)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-key"] == "pcsk-test-key"
        assert request.headers["x-pinecone-api-version"] == "2025-10"
        assert request.headers["host"] == "api.pinecone.io"
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"data": [{"values": [0.1] * 384}]},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(embedder, "_client", lambda: client)

    passage = await embedder.embed("Likes crispy dosa", input_type="passage")
    query = await embedder.embed("morning dosa", input_type="query")
    assert passage and len(passage) == 384
    assert query and len(query) == 384
    assert [p["parameters"]["input_type"] for p in seen] == ["passage", "query"]
    assert all(p["parameters"]["dimension"] == 384 for p in seen)
    assert await embedder.embed("[credential removed]", input_type="passage") is None
    assert len(seen) == 2
    await client.aclose()
