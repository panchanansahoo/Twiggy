"""Real PostgreSQL tests for user_memories, conversation_summaries, RLS, caps, and isolation."""

from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from app.models.memory import ConversationSummary, UserMemory
from app.schemas.memory import MemoryCreate, RememberInput
from app.services import memories
from tests.loopback import running_api
from tests.seeded import api, seeded_engine

__all__ = ["api", "seeded_engine"]
pytestmark = pytest.mark.integration


async def _issue(client: AsyncClient, **changes: object) -> dict[str, str]:
    body = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanuts"], "budget": 500, **changes}
    res = await client.post("/api/eval/token", json=body)
    assert res.status_code == 200
    return {"Authorization": "Bearer " + str(res.json()["token"])}


async def test_memory_crud_owner_isolation_and_safety_rejection(client: AsyncClient) -> None:
    a = await _issue(client)
    b = await _issue(client)

    created = await client.post(
        "/api/memories",
        headers=a,
        json={"category": "like", "polarity": "positive", "display_text": "Loves masala dosa"},
    )
    assert created.status_code == 201
    mid = created.json()["id"]
    assert created.json()["source"] == "explicit"
    assert created.json()["pinned"] is True

    # Safety terms cannot bypass Profile via soft memories.
    for bad in (
        "Allergic to peanuts",
        "I am Jain",
        "Budget is ₹400",
        "No dairy please",
    ):
        denied = await client.post(
            "/api/memories",
            headers=a,
            json={"category": "note", "polarity": "negative", "display_text": bad},
        )
        assert denied.status_code == 422, bad

    # Credentials are redacted/rejected instead of stored.
    cred = await client.post(
        "/api/memories",
        headers=a,
        json={
            "category": "note",
            "polarity": "neutral",
            "display_text": "Bearer sk-1234567890abcdef1234567890",
        },
    )
    assert cred.status_code == 422

    # Owner B cannot view, edit, or delete Owner A's memories.
    list_b = await client.get("/api/memories", headers=b)
    assert list_b.status_code == 200 and list_b.json()["memories"] == []
    assert (
        await client.patch(f"/api/memories/{mid}", headers=b, json={"pinned": False})
    ).status_code == 404
    assert (await client.delete(f"/api/memories/{mid}", headers=b)).status_code == 404

    # Owner A updates, lists with lexical query, and deletes.
    patched = await client.patch(
        f"/api/memories/{mid}",
        headers=a,
        json={"display_text": "Loves crispy dosa", "pinned": False},
    )
    assert patched.status_code == 200 and patched.json()["display_text"] == "Loves crispy dosa"
    found = await client.get("/api/memories?q=crispy", headers=a)
    assert found.status_code == 200 and [m["id"] for m in found.json()["memories"]] == [mid]
    assert found.json()["vector_mode"] == "lexical"

    # Bulk wipe requires explicit confirm=true.
    assert (await client.delete("/api/memories", headers=a)).status_code == 422
    deleted = await client.delete(f"/api/memories/{mid}", headers=a)
    assert deleted.status_code == 200 and deleted.json()["deleted_count"] == 1
    assert (await client.get("/api/memories", headers=a)).json()["memories"] == []


async def test_clear_inferred_keeps_explicit_while_forget_all_wipes_everything(
    api: FastAPI,
) -> None:
    async with running_api(api) as url:
        api.state.genie_mcp_port = urlsplit(url).port
        async with AsyncClient(base_url=url, trust_env=False, timeout=30) as client:
            headers = await _issue(client)
            me = (await client.get("/api/auth/me", headers=headers)).json()["id"]
            owner = UUID(me)
            exp = await client.post(
                "/api/memories",
                headers=headers,
                json={
                    "category": "cuisine",
                    "polarity": "positive",
                    "display_text": "Likes South Indian",
                },
            )
            assert exp.status_code == 201

            app_state = api.state
            async with app_state.database.sessions() as db:
                await memories.upsert_memory(
                    db,
                    owner,
                    RememberInput(
                        category="like",
                        polarity="positive",
                        canonical_key="term:idli",
                        display_text="Likes idli",
                        source="inferred",
                        pinned=False,
                    ),
                )
                await db.commit()

            # Create a conversation and summary.
            chat = await client.post(
                "/api/chat", headers=headers, json={"message": "Show veg dosa"}
            )
            assert chat.status_code == 200
            cid = chat.json()["conversation_id"]
            sums = await client.get("/api/conversations/summaries", headers=headers)
            assert sums.status_code == 200 and any(
                s["conversation_id"] == cid for s in sums.json()["summaries"]
            )

            # DELETE /api/preferences/inferred clears inferred note, keeps explicit note & summary.
            assert (
                await client.delete("/api/preferences/inferred", headers=headers)
            ).status_code == 200
            after = (
                await client.get("/api/memories?include_summaries=true", headers=headers)
            ).json()
            assert [m["display_text"] for m in after["memories"]] == ["Likes South Indian"]
            assert len(after["summaries"]) >= 1

            # DELETE /api/memories?confirm=true wipes explicit notes and summaries.
            wiped = await client.delete("/api/memories?confirm=true", headers=headers)
            assert wiped.status_code == 200 and wiped.json()["deleted"] >= 2
            final = (
                await client.get("/api/memories?include_summaries=true", headers=headers)
            ).json()
            assert final["memories"] == [] and final["summaries"] == []


async def test_rls_enabled_and_lru_pruning_preserves_explicit(
    api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    app_state = api.state
    async with seeded_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT relname, relrowsecurity FROM pg_class "
                    "WHERE relnamespace = ("
                    "SELECT oid FROM pg_namespace WHERE nspname = current_schema()"
                    ") AND relname IN ('user_memories', 'conversation_summaries')"
                )
            )
        ).all()
        assert {str(r[0]): bool(r[1]) for r in rows} == {
            "user_memories": True,
            "conversation_summaries": True,
        }

    from sqlalchemy import delete as sa_delete
    from sqlalchemy import select

    from app.models.catalog import City, Diet
    from app.models.identity import User, UserProfile

    async with app_state.database.sessions() as db:
        city_id = await db.scalar(select(City.id).limit(1))
        diet_id = await db.scalar(select(Diet.id).limit(1))
        assert city_id is not None and diet_id is not None
        user = User(is_evaluation=True)
        db.add(user)
        await db.flush()
        db.add(UserProfile(user_id=user.id, city_id=city_id, diet_id=diet_id))
        await db.commit()
        owner = user.id
        try:
            await memories.create_explicit(
                db,
                owner,
                MemoryCreate(category="note", polarity="positive", display_text="Pinned fav"),
            )
            base = datetime.now(UTC) - timedelta(hours=300)
            # 1 explicit + 199 inferred = exact MAX_MEMORIES_PER_USER cap (200).
            # Inserting one more must prune exactly 1 oldest inferred row, keeping total == 200.
            db.add_all(
                [
                    UserMemory(
                        id=uuid4(),
                        user_id=owner,
                        category="like",
                        polarity="positive",
                        canonical_key=f"term:item{i:03d}",
                        display_text=f"Likes item {i:03d}",
                        source="inferred",
                        pinned=False,
                        confidence=0.6,
                        evidence_count=1,
                        last_seen_at=base + timedelta(hours=i),
                        updated_at=base + timedelta(hours=i),
                    )
                    for i in range(memories.MAX_MEMORIES_PER_USER - 1)
                ]
            )
            await db.commit()
            view, pruned = await memories.upsert_memory(
                db,
                owner,
                RememberInput(
                    category="like",
                    polarity="positive",
                    canonical_key="term:newest",
                    display_text="Likes newest",
                    source="inferred",
                    pinned=False,
                ),
            )
            await db.commit()
            assert view.canonical_key == "term:newest"
            assert len(pruned) == 1
            remaining = (
                await db.scalars(
                    select(UserMemory.canonical_key).where(UserMemory.user_id == owner)
                )
            ).all()
            assert len(remaining) == memories.MAX_MEMORIES_PER_USER
            assert "term:item000" not in remaining
            assert any("pinned fav" in k for k in remaining)
        finally:
            await db.execute(
                sa_delete(ConversationSummary).where(ConversationSummary.user_id == owner)
            )
            await db.execute(sa_delete(UserMemory).where(UserMemory.user_id == owner))
            await db.execute(sa_delete(User).where(User.id == owner))
            await db.commit()


async def test_retry_pending_vectors_and_summary_tie_break(
    api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    from sqlalchemy import delete as sa_delete
    from sqlalchemy import select

    from app.models.catalog import City, Diet
    from app.models.conversation import Conversation
    from app.models.identity import User, UserProfile
    from app.schemas.memory import SummaryListQuery

    class _FakeEmbedder:
        enabled = True
        model = "fake-embed"
        dimensions = 4

        def circuit_open(self) -> bool:
            return False

        async def embed(self, text: str, *, input_type: str) -> list[float] | None:
            return [0.1, 0.2, 0.3, 0.4]

        async def aclose(self) -> None:
            return None

    class _FakeStore:
        enabled = True

        def __init__(self) -> None:
            self.upserted: list[str] = []

        def circuit_open(self) -> bool:
            return False

        async def upsert(
            self,
            owner: UUID,
            *,
            kind: str,
            record_id: UUID,
            values: list[float],
            embedding_model: str,
            updated_ts: int,
            **_: object,
        ) -> bool:
            self.upserted.append(f"{kind}:{record_id}")
            return True

    fake_embedder = _FakeEmbedder()
    fake_store = _FakeStore()
    app_state = api.state
    async with app_state.database.sessions() as db:
        city_id = await db.scalar(select(City.id).limit(1))
        diet_id = await db.scalar(select(Diet.id).limit(1))
        assert city_id is not None and diet_id is not None
        user = User(is_evaluation=True)
        db.add(user)
        await db.flush()
        db.add(UserProfile(user_id=user.id, city_id=city_id, diet_id=diet_id))
        old_conv = Conversation(id=uuid4(), user_id=user.id)
        new_conv = Conversation(id=uuid4(), user_id=user.id)
        db.add_all([old_conv, new_conv])
        await db.flush()
        now = datetime.now(UTC)
        settled = now - timedelta(minutes=5)
        too_fresh = now - timedelta(seconds=5)
        too_old_failed = now - timedelta(hours=30)
        pending_mem = UserMemory(
            id=uuid4(),
            user_id=user.id,
            category="like",
            polarity="positive",
            canonical_key="term:idli",
            display_text="Likes idli",
            source="explicit",
            pinned=True,
            confidence=1.0,
            evidence_count=1,
            last_seen_at=settled,
            updated_at=settled,
            vector_status="pending",
        )
        fresh_mem = UserMemory(
            id=uuid4(),
            user_id=user.id,
            category="like",
            polarity="positive",
            canonical_key="term:upma",
            display_text="Likes upma",
            source="explicit",
            pinned=True,
            confidence=1.0,
            evidence_count=1,
            last_seen_at=too_fresh,
            updated_at=too_fresh,
            vector_status="pending",
        )
        expired_failed = UserMemory(
            id=uuid4(),
            user_id=user.id,
            category="like",
            polarity="positive",
            canonical_key="term:vada",
            display_text="Likes vada",
            source="explicit",
            pinned=True,
            confidence=1.0,
            evidence_count=1,
            last_seen_at=too_old_failed,
            updated_at=too_old_failed,
            vector_status="failed",
        )
        db.add_all(
            [
                pending_mem,
                fresh_mem,
                expired_failed,
                ConversationSummary(
                    conversation_id=old_conv.id,
                    user_id=user.id,
                    title="Old chat",
                    summary_text="Old summary",
                    last_intent="search",
                    last_dish_ids=[],
                    updated_at=now - timedelta(minutes=10),
                    vector_status="failed",
                ),
                ConversationSummary(
                    conversation_id=new_conv.id,
                    user_id=user.id,
                    title="New chat",
                    summary_text="New summary",
                    last_intent="search",
                    last_dish_ids=[],
                    updated_at=now - timedelta(minutes=2),
                    vector_status="synced",
                ),
            ]
        )
        await db.commit()
        owner = user.id
        try:
            synced = await memories.retry_pending_vectors(
                db,
                embedder=fake_embedder,
                store=fake_store,  # type: ignore[arg-type]
            )
            assert synced == 2
            assert set(fake_store.upserted) == {
                f"memory:{pending_mem.id}",
                f"summary:{old_conv.id}",
            }
            statuses = {
                r.id: r.vector_status
                for r in (
                    await db.scalars(select(UserMemory).where(UserMemory.user_id == owner))
                ).all()
            }
            assert statuses[pending_mem.id] == "synced"
            assert statuses[fresh_mem.id] == "pending"
            assert statuses[expired_failed.id] == "failed"

            # Tie scores sort newest summary first.
            tie = await memories.list_summaries(
                db,
                owner,
                SummaryListQuery(limit=5, query="chat"),
                precomputed_scores={old_conv.id: 0.8, new_conv.id: 0.8},
            )
            assert [s.conversation_id for s in tie.summaries] == [new_conv.id, old_conv.id]
        finally:
            await db.execute(
                sa_delete(ConversationSummary).where(ConversationSummary.user_id == owner)
            )
            await db.execute(sa_delete(UserMemory).where(UserMemory.user_id == owner))
            await db.execute(sa_delete(Conversation).where(Conversation.user_id == owner))
            await db.execute(sa_delete(User).where(User.id == owner))
            await db.commit()


def test_memory_settings_reject_insecure_hosts() -> None:
    coerced = Settings(
        _env_file=None,
        postgres_password="test-only",
        jwt_secret="test-signing-key-only-for-unit-tests",
        nvidia_embedding_dimensions="1024",
        memory_embedding_dimensions="",
        memory_embedding_timeout_seconds="",
    )
    assert coerced.nvidia_embedding_dimensions == 1024
    assert coerced.effective_embedding_dimensions == 1024
    assert coerced.effective_embedding_timeout_seconds == 4.0
    override = Settings(
        _env_file=None,
        postgres_password="test-only",
        jwt_secret="test-signing-key-only-for-unit-tests",
        memory_embedding_dimensions="512",
        memory_embedding_timeout_seconds="2.5",
        memory_owner_hash_secret="dedicated-owner-secret-at-least-32-bytes",
    )
    assert override.effective_embedding_dimensions == 512
    assert override.effective_embedding_timeout_seconds == 2.5
    assert override.effective_memory_owner_secret == b"dedicated-owner-secret-at-least-32-bytes"
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            postgres_password="test-only",
            jwt_secret="test-signing-key-only-for-unit-tests",
            memory_owner_hash_secret="too-short",
        )
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            postgres_password="test-only",
            jwt_secret="test-signing-key-only-for-unit-tests",
            nvidia_embedding_dimensions=999,
        )
    for bad in (
        "http://integrate.api.nvidia.com/v1",
        "https://localhost/v1",
        "https://127.0.0.1/v1",
        "https://user:pass@example.pinecone.io",
        "https://example.pinecone.io?x=1",
    ):
        with pytest.raises(ValueError):
            Settings(
                _env_file=None,
                postgres_password="test-only",
                jwt_secret="test-signing-key-only-for-unit-tests",
                pinecone_index_host=bad,
            )
