"""Opt-in live smoke test against configured embedder + Pinecone Serverless (MEMORY_LIVE=1)."""

import asyncio
import os
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.integrations.embeddings import configured_embedder
from app.integrations.vector_store import PineconeStore

pytestmark = pytest.mark.live_provider


async def test_live_nvidia_and_pinecone_roundtrip() -> None:
    if os.environ.get("MEMORY_LIVE") != "1":
        pytest.skip("Set MEMORY_LIVE=1 with embedding and Pinecone credentials in .env")
    settings = Settings()
    embedder = configured_embedder(settings)
    store = PineconeStore(settings)
    if not embedder.enabled or not store.enabled:
        pytest.skip("Embedding or Pinecone memory integration is disabled")
    owner = uuid4()
    other_owner = uuid4()
    record_id = uuid4()
    try:
        vec = await embedder.embed(
            "Likes crispy South Indian masala dosa for breakfast", input_type="passage"
        )
        assert vec is not None and len(vec) == settings.nvidia_embedding_dimensions
        assert await store.upsert(
            owner,
            kind="memory",
            record_id=record_id,
            values=vec,
            embedding_model=embedder.model,
            updated_ts=1766852000,
            category="like",
            polarity="positive",
            source="explicit",
            meal="breakfast",
        )
        qvec = await embedder.embed("morning dosa craving", input_type="query")
        assert qvec is not None
        hits = []
        for _ in range(10):
            hits = await store.query(
                owner, vector=qvec, embedding_model=embedder.model, kind="memory"
            )
            if hits:
                break
            await asyncio.sleep(1.5)
        assert any(h.record_id == record_id for h in hits)
        foreign = await store.query(
            other_owner, vector=qvec, embedding_model=embedder.model, kind="memory"
        )
        assert foreign == []
    finally:
        await store.delete_owner(owner, fallback_ids=[f"mem:{record_id}"])
        await store.aclose()
        await embedder.aclose()
