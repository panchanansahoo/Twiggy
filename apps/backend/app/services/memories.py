"""Authoritative PostgreSQL storage for soft preference memories and thread summaries.

External Pinecone/NVIDIA embedding and Pinecone vector calls run outside DB transactions and locks.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.memory import sanitize
from app.agent.streaming import clean_display
from app.core.memory_terms import has_safety_term, normalize_key
from app.guardrails.errors import Code, Denied
from app.integrations.embeddings import MemoryEmbedder
from app.integrations.vector_store import PineconeStore
from app.models.conversation import Conversation
from app.models.identity import UserProfile
from app.models.memory import ConversationSummary, UserMemory
from app.schemas.memory import (
    ConversationSummaryView,
    ForgetInput,
    ForgetResult,
    MemoryCategory,
    MemoryCreate,
    MemoryListResult,
    MemoryPatch,
    MemoryPolarity,
    MemoryQuery,
    MemorySource,
    MemoryView,
    RememberInput,
    SummaryListQuery,
    SummaryListResult,
    VectorMode,
    VectorStatus,
)
from app.schemas.preferences import Meal

MAX_MEMORIES_PER_USER = 200
MAX_MEMORY_TEXT = 240
MAX_SUMMARY_TEXT = 600
MAX_SUMMARY_TITLE = 80


def vector_mode(embedder: MemoryEmbedder | None, store: PineconeStore | None) -> VectorMode:
    if embedder is not None and store is not None and embedder.enabled and store.enabled:
        return "pinecone"
    return "lexical"


def _clean_text(raw: str, limit: int) -> str:
    cleaned = clean_display(sanitize(raw.strip()))
    if not cleaned or cleaned == "[credential removed]":
        raise Denied(Code.VALIDATION_ERROR)
    return cleaned[:limit]


def _to_view(row: UserMemory, *, score: float | None = None) -> MemoryView:
    return MemoryView(
        id=row.id,
        category=cast(MemoryCategory, row.category),
        polarity=cast(MemoryPolarity, row.polarity),
        canonical_key=row.canonical_key,
        display_text=row.display_text,
        meal=cast(Meal | None, row.meal),
        source=cast(MemorySource, row.source),
        pinned=row.pinned,
        confidence=round(float(row.confidence), 3),
        evidence_count=row.evidence_count,
        last_seen_at=row.last_seen_at,
        updated_at=row.updated_at,
        vector_status=cast(VectorStatus, row.vector_status),
        score=round(score, 4) if score is not None else None,
    )


def _summary_view(
    row: ConversationSummary, *, score: float | None = None
) -> ConversationSummaryView:
    return ConversationSummaryView(
        conversation_id=row.conversation_id,
        title=row.title,
        summary_text=row.summary_text,
        last_intent=row.last_intent,
        last_cuisine=row.last_cuisine,
        last_restaurant_id=row.last_restaurant_id,
        last_restaurant_name=row.last_restaurant_name,
        last_dish_ids=list(row.last_dish_ids),
        order_placed_id=row.order_placed_id,
        updated_at=row.updated_at,
        score=round(score, 4) if score is not None else None,
    )


async def _prune_inferred_if_needed(db: AsyncSession, owner: UUID) -> list[str]:
    total = int(
        await db.scalar(
            select(func.count()).select_from(UserMemory).where(UserMemory.user_id == owner)
        )
        or 0
    )
    overflow = total + 1 - MAX_MEMORIES_PER_USER
    if overflow <= 0:
        return []
    victims = (
        await db.scalars(
            select(UserMemory.id)
            .where(
                UserMemory.user_id == owner,
                UserMemory.source == "inferred",
                UserMemory.pinned.is_(False),
            )
            .order_by(UserMemory.last_seen_at.asc(), UserMemory.id.asc())
            .limit(overflow)
        )
    ).all()
    if not victims:
        raise Denied(Code.VALIDATION_ERROR)
    await db.execute(
        delete(UserMemory).where(UserMemory.user_id == owner, UserMemory.id.in_(victims))
    )
    return [f"mem:{vid}" for vid in victims]


async def upsert_memory(
    db: AsyncSession,
    owner: UUID,
    data: RememberInput,
    *,
    embedder: MemoryEmbedder | None = None,
    store: PineconeStore | None = None,
) -> tuple[MemoryView, list[str]]:
    """Upsert soft memory atomically; never stores diet, allergen, or budget rules."""
    display = _clean_text(data.display_text, MAX_MEMORY_TEXT)
    if has_safety_term(display) or has_safety_term(data.canonical_key):
        raise Denied(Code.VALIDATION_ERROR)
    prefix = (
        data.category if data.category in ("cuisine", "dish", "restaurant", "spice") else "term"
    )
    key = normalize_key(data.canonical_key, prefix=prefix)
    if not key:
        raise Denied(Code.VALIDATION_ERROR)
    now = datetime.now(UTC)
    initial_confidence = 1.0 if data.source == "explicit" else 0.55
    pending_sync = vector_mode(embedder, store) == "pinecone"
    valid_conv: UUID | None = None
    if data.conversation_id is not None:
        valid_conv = await db.scalar(
            select(Conversation.id).where(
                Conversation.id == data.conversation_id, Conversation.user_id == owner
            )
        )

    await db.scalar(
        select(UserProfile.user_id).where(UserProfile.user_id == owner).with_for_update()
    )
    existing = await db.scalar(
        select(UserMemory).where(
            UserMemory.user_id == owner,
            UserMemory.category == data.category,
            UserMemory.canonical_key == key,
            func.coalesce(UserMemory.meal, "") == (data.meal or ""),
        )
    )
    if existing is None:
        pruned_ids = await _prune_inferred_if_needed(db, owner)
    else:
        pruned_ids = []

    stmt = pg_insert(UserMemory).values(
        user_id=owner,
        category=data.category,
        polarity=data.polarity,
        canonical_key=key,
        display_text=display,
        meal=data.meal,
        source=data.source,
        pinned=data.pinned or data.source == "explicit",
        confidence=initial_confidence,
        evidence_count=1,
        source_conversation_id=valid_conv,
        last_seen_at=now,
        updated_at=now,
        vector_status="pending" if pending_sync else "none",
        embedding_model=embedder.model if pending_sync and embedder else None,
    )
    is_explicit_new = data.source == "explicit"
    row = (
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[
                    UserMemory.user_id,
                    UserMemory.category,
                    UserMemory.canonical_key,
                    text("coalesce(meal, '')"),
                ],
                set_={
                    "polarity": data.polarity if is_explicit_new else UserMemory.polarity,
                    "display_text": display if is_explicit_new else UserMemory.display_text,
                    "source": "explicit" if is_explicit_new else UserMemory.source,
                    "pinned": True if (is_explicit_new or data.pinned) else UserMemory.pinned,
                    "confidence": (
                        1.0
                        if is_explicit_new
                        else func.least(
                            0.95,
                            func.greatest(
                                UserMemory.confidence,
                                UserMemory.confidence
                                + text(
                                    "CASE WHEN user_memories.source_conversation_id "
                                    "IS DISTINCT FROM excluded.source_conversation_id "
                                    "THEN 0.15 ELSE 0.05 END"
                                ),
                            ),
                        )
                    ),
                    "evidence_count": UserMemory.evidence_count + 1,
                    "source_conversation_id": func.coalesce(
                        valid_conv, UserMemory.source_conversation_id
                    ),
                    "last_seen_at": now,
                    "updated_at": now,
                    "vector_status": "pending" if pending_sync else UserMemory.vector_status,
                    "embedding_model": (
                        embedder.model if pending_sync and embedder else UserMemory.embedding_model
                    ),
                },
            ).returning(UserMemory)
        )
    ).scalar_one()
    view = _to_view(row)
    return view, pruned_ids


async def sync_memory_vector(
    db: AsyncSession,
    owner: UUID,
    view: MemoryView,
    *,
    embedder: MemoryEmbedder | None,
    store: PineconeStore | None,
    pruned_ids: Sequence[str] = (),
) -> None:
    """Call NVIDIA + Pinecone strictly outside write locks and persist sync status."""
    if not embedder or not store or not (embedder.enabled and store.enabled):
        return
    if pruned_ids:
        await store.delete_ids(owner, pruned_ids)
    text_for_embed = f"{view.category} {view.polarity} {view.meal or 'any'} {view.display_text}"
    vector = await embedder.embed(text_for_embed, input_type="passage")
    status: VectorStatus = "failed"
    if vector is not None:
        ok = await store.upsert(
            owner,
            kind="memory",
            record_id=view.id,
            values=vector,
            embedding_model=embedder.model,
            updated_ts=int(view.updated_at.timestamp()),
            category=view.category,
            polarity=view.polarity,
            source=view.source,
            meal=view.meal,
        )
        if ok:
            status = "synced"
    await db.execute(
        update(UserMemory)
        .where(
            UserMemory.id == view.id,
            UserMemory.user_id == owner,
            UserMemory.updated_at == view.updated_at,
        )
        .values(vector_status=status, embedding_model=embedder.model)
    )
    await db.commit()
    view.vector_status = status


async def create_explicit(
    db: AsyncSession,
    owner: UUID,
    data: MemoryCreate,
    *,
    embedder: MemoryEmbedder | None = None,
    store: PineconeStore | None = None,
) -> MemoryView:
    key = data.canonical_key or data.display_text
    view, pruned = await upsert_memory(
        db,
        owner,
        RememberInput(
            category=data.category,
            polarity=data.polarity,
            canonical_key=key,
            display_text=data.display_text,
            meal=data.meal,
            source="explicit",
            pinned=data.pinned,
        ),
        embedder=embedder,
        store=store,
    )
    await db.commit()
    await sync_memory_vector(db, owner, view, embedder=embedder, store=store, pruned_ids=pruned)
    return view


async def patch_memory(
    db: AsyncSession,
    owner: UUID,
    memory_id: UUID,
    data: MemoryPatch,
    *,
    embedder: MemoryEmbedder | None = None,
    store: PineconeStore | None = None,
) -> MemoryView:
    row = await db.scalar(
        select(UserMemory)
        .where(UserMemory.id == memory_id, UserMemory.user_id == owner)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(404)
    fields = data.model_fields_set
    if "display_text" in fields and data.display_text is not None:
        cleaned = _clean_text(data.display_text, MAX_MEMORY_TEXT)
        if has_safety_term(cleaned):
            raise Denied(Code.VALIDATION_ERROR)
        row.display_text = cleaned
    if "polarity" in fields and data.polarity is not None:
        row.polarity = data.polarity
    if "meal" in fields:
        row.meal = data.meal
    if "pinned" in fields and data.pinned is not None:
        row.pinned = data.pinned
    row.updated_at = datetime.now(UTC)
    pending_sync = vector_mode(embedder, store) == "pinecone"
    if pending_sync:
        row.vector_status = "pending"
    await db.flush()
    view = _to_view(row)
    await db.commit()
    await sync_memory_vector(db, owner, view, embedder=embedder, store=store)
    return view


async def delete_memory_by_id(
    db: AsyncSession,
    owner: UUID,
    memory_id: UUID,
    *,
    store: PineconeStore | None = None,
) -> ForgetResult:
    row = await db.scalar(
        select(UserMemory).where(UserMemory.id == memory_id, UserMemory.user_id == owner)
    )
    if row is None:
        raise HTTPException(404)
    label = row.display_text
    await db.execute(
        delete(UserMemory).where(UserMemory.id == memory_id, UserMemory.user_id == owner)
    )
    await db.commit()
    if store is not None and store.enabled:
        await store.delete_ids(owner, [f"mem:{memory_id}"])
    return ForgetResult(deleted_count=1, deleted_texts=[label])


async def forget_memory(
    db: AsyncSession,
    owner: UUID,
    data: ForgetInput,
    *,
    store: PineconeStore | None = None,
) -> ForgetResult:
    if data.memory_id is not None:
        row = await db.scalar(
            select(UserMemory).where(UserMemory.id == data.memory_id, UserMemory.user_id == owner)
        )
        if row is None:
            raise Denied(Code.NOT_FOUND)
        matches = [row]
    elif data.canonical_key:
        norm = normalize_key(data.canonical_key)
        matches = list(
            (
                await db.scalars(
                    select(UserMemory).where(
                        UserMemory.user_id == owner,
                        or_(
                            UserMemory.canonical_key == data.canonical_key.casefold().strip(),
                            UserMemory.canonical_key == norm,
                            UserMemory.canonical_key.ilike(f"%:{data.canonical_key.strip()}%"),
                        ),
                    )
                )
            ).all()
        )
    elif data.query:
        term = data.query.strip()
        if not term:
            raise Denied(Code.VALIDATION_ERROR)
        pattern = f"%{term}%"
        matches = list(
            (
                await db.scalars(
                    select(UserMemory)
                    .where(
                        UserMemory.user_id == owner,
                        or_(
                            UserMemory.display_text.ilike(pattern),
                            UserMemory.canonical_key.ilike(pattern),
                        ),
                    )
                    .order_by(UserMemory.pinned.desc(), UserMemory.last_seen_at.desc())
                    .limit(10)
                )
            ).all()
        )
    else:
        raise Denied(Code.VALIDATION_ERROR)
    if not matches:
        return ForgetResult(deleted_count=0)
    if len(matches) > 1 and data.memory_id is None and not data.canonical_key:
        return ForgetResult(
            deleted_count=0,
            ambiguous_matches=[_to_view(m) for m in matches],
        )
    ids = [m.id for m in matches]
    labels = [m.display_text for m in matches]
    await db.execute(delete(UserMemory).where(UserMemory.user_id == owner, UserMemory.id.in_(ids)))
    await db.commit()
    if store is not None and store.enabled:
        await store.delete_ids(owner, [f"mem:{mid}" for mid in ids])
    return ForgetResult(deleted_count=len(ids), deleted_texts=labels)


async def delete_inferred_memories(db: AsyncSession, owner: UUID) -> list[str]:
    """Delete auto-learned soft notes inside the caller's transaction; return vector IDs."""
    rows = (
        await db.scalars(
            delete(UserMemory)
            .where(UserMemory.user_id == owner, UserMemory.source == "inferred")
            .returning(UserMemory.id)
        )
    ).all()
    return [f"mem:{mid}" for mid in rows]


async def clear_all_memories(
    db: AsyncSession,
    owner: UUID,
    *,
    store: PineconeStore | None = None,
) -> int:
    """Wipe memories + thread summaries and reset inference_since. Keeps Profile & receipts."""
    await db.scalar(
        select(UserProfile.user_id).where(UserProfile.user_id == owner).with_for_update()
    )
    mem_ids = [
        f"mem:{mid}"
        for mid in (
            await db.scalars(
                delete(UserMemory).where(UserMemory.user_id == owner).returning(UserMemory.id)
            )
        ).all()
    ]
    sum_ids = [
        f"sum:{cid}"
        for cid in (
            await db.scalars(
                delete(ConversationSummary)
                .where(ConversationSummary.user_id == owner)
                .returning(ConversationSummary.conversation_id)
            )
        ).all()
    ]
    now = await db.scalar(select(func.clock_timestamp()))
    await db.execute(
        update(UserProfile)
        .where(UserProfile.user_id == owner)
        .values(inference_since=now, version=UserProfile.version + 1)
    )
    await db.commit()
    if store is not None and store.enabled:
        await store.delete_owner(owner, fallback_ids=[*mem_ids, *sum_ids])
    return len(mem_ids) + len(sum_ids)


async def list_memories(
    db: AsyncSession,
    owner: UUID,
    query: MemoryQuery,
    *,
    embedder: MemoryEmbedder | None = None,
    store: PineconeStore | None = None,
    include_summaries: bool = False,
) -> MemoryListResult:
    mode = vector_mode(embedder, store)
    scores: dict[UUID, float] = {}
    summary_scores: dict[UUID, float] = {}
    term = (query.query or "").strip()
    used_vector = False
    if term and mode == "pinecone" and embedder is not None and store is not None:
        vec = await embedder.embed(clean_display(sanitize(term)), input_type="query")
        if vec is not None:
            source_filter = None if query.source == "all" else query.source
            hits = await store.query(
                owner,
                vector=vec,
                embedding_model=embedder.model,
                kind=None if include_summaries else "memory",
                top_k=min(query.limit + 10, 50),
                source=source_filter,
                category=query.category,
            )
            for hit in hits:
                if hit.kind == "memory":
                    scores[hit.record_id] = max(scores.get(hit.record_id, -1.0), hit.score)
                else:
                    summary_scores[hit.record_id] = max(
                        summary_scores.get(hit.record_id, -1.0), hit.score
                    )
            used_vector = bool(scores or summary_scores)

    stmt = select(UserMemory).where(UserMemory.user_id == owner)
    if query.source != "all":
        stmt = stmt.where(UserMemory.source == query.source)
    if query.category is not None:
        stmt = stmt.where(UserMemory.category == query.category)
    if term:
        pattern = f"%{term}%"
        if used_vector and scores:
            stmt = stmt.where(
                or_(
                    UserMemory.id.in_(list(scores.keys())),
                    UserMemory.display_text.ilike(pattern),
                    UserMemory.canonical_key.ilike(pattern),
                )
            )
        else:
            stmt = stmt.where(
                or_(
                    UserMemory.display_text.ilike(pattern),
                    UserMemory.canonical_key.ilike(pattern),
                )
            )
    rows = list(
        (
            await db.scalars(
                stmt.order_by(UserMemory.pinned.desc(), UserMemory.last_seen_at.desc()).limit(
                    query.limit
                )
            )
        ).all()
    )
    views = [_to_view(r, score=scores.get(r.id)) for r in rows]
    if used_vector:
        views.sort(
            key=lambda v: (
                -(v.score if v.score is not None else -1.0),
                not v.pinned,
                v.display_text,
            )
        )
    summaries: list[ConversationSummaryView] = []
    if include_summaries:
        s_result = await list_summaries(
            db,
            owner,
            SummaryListQuery(limit=5, query=term or None),
            precomputed_scores=summary_scores if used_vector else None,
            embedder=embedder if not term else None,
            store=store if not term else None,
        )
        summaries = s_result.summaries
    return MemoryListResult(
        memories=views,
        summaries=summaries,
        vector_mode="pinecone" if mode == "pinecone" else "lexical",
    )


async def list_soft_signals(db: AsyncSession, owner: UUID) -> list[MemoryView]:
    rows = (
        await db.scalars(
            select(UserMemory)
            .where(UserMemory.user_id == owner)
            .order_by(
                UserMemory.pinned.desc(),
                UserMemory.confidence.desc(),
                UserMemory.last_seen_at.desc(),
            )
            .limit(MAX_MEMORIES_PER_USER)
        )
    ).all()
    return [_to_view(r) for r in rows]


async def upsert_summary(
    db: AsyncSession,
    owner: UUID,
    conversation_id: UUID,
    *,
    title: str,
    summary_text: str,
    last_intent: str,
    last_cuisine: str | None = None,
    last_restaurant_id: str | None = None,
    last_restaurant_name: str | None = None,
    last_dish_ids: Sequence[str] = (),
    order_placed_id: UUID | None = None,
    embedder: MemoryEmbedder | None = None,
    store: PineconeStore | None = None,
) -> ConversationSummaryView:
    safe_title = clean_display(sanitize(title.strip()))[:MAX_SUMMARY_TITLE] or "Genie chat"
    safe_text = clean_display(sanitize(summary_text.strip()))[:MAX_SUMMARY_TEXT] or safe_title
    if safe_title == "[credential removed]":
        safe_title = "Genie chat"
    if safe_text == "[credential removed]":
        safe_text = "Genie conversation"
    safe_venue_name = (
        clean_display(sanitize(last_restaurant_name.strip()))[:120]
        if last_restaurant_name
        else None
    )
    if safe_venue_name == "[credential removed]":
        safe_venue_name = None
    safe_cuisine = clean_display(sanitize(last_cuisine.strip()))[:80] if last_cuisine else None
    if safe_cuisine == "[credential removed]":
        safe_cuisine = None
    now = datetime.now(UTC)
    pending_sync = vector_mode(embedder, store) == "pinecone"
    stmt = pg_insert(ConversationSummary).values(
        conversation_id=conversation_id,
        user_id=owner,
        title=safe_title,
        summary_text=safe_text,
        last_intent=last_intent[:32] or "chat",
        last_cuisine=safe_cuisine,
        last_restaurant_id=last_restaurant_id,
        last_restaurant_name=safe_venue_name,
        last_dish_ids=list(last_dish_ids)[:5],
        order_placed_id=order_placed_id,
        updated_at=now,
        vector_status="pending" if pending_sync else "none",
        embedding_model=embedder.model if pending_sync and embedder else None,
    )
    row = (
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[ConversationSummary.conversation_id],
                set_={
                    "title": safe_title,
                    "summary_text": safe_text,
                    "last_intent": last_intent[:32] or "chat",
                    "last_cuisine": safe_cuisine,
                    "last_restaurant_id": last_restaurant_id,
                    "last_restaurant_name": safe_venue_name,
                    "last_dish_ids": list(last_dish_ids)[:5],
                    "order_placed_id": func.coalesce(
                        order_placed_id, ConversationSummary.order_placed_id
                    ),
                    "updated_at": now,
                    "vector_status": "pending"
                    if pending_sync
                    else ConversationSummary.vector_status,
                    "embedding_model": (
                        embedder.model
                        if pending_sync and embedder
                        else ConversationSummary.embedding_model
                    ),
                },
            ).returning(ConversationSummary)
        )
    ).scalar_one()
    view = _summary_view(row)
    await db.commit()
    if pending_sync and embedder is not None and store is not None:
        vec = await embedder.embed(f"{safe_title}. {safe_text}", input_type="passage")
        status: VectorStatus = "failed"
        if vec is not None:
            ok = await store.upsert(
                owner,
                kind="summary",
                record_id=conversation_id,
                values=vec,
                embedding_model=embedder.model,
                updated_ts=int(now.timestamp()),
            )
            if ok:
                status = "synced"
        await db.execute(
            update(ConversationSummary)
            .where(
                ConversationSummary.conversation_id == conversation_id,
                ConversationSummary.user_id == owner,
                ConversationSummary.updated_at == now,
            )
            .values(vector_status=status, embedding_model=embedder.model)
        )
        await db.commit()
    return view


async def list_summaries(
    db: AsyncSession,
    owner: UUID,
    query: SummaryListQuery,
    *,
    embedder: MemoryEmbedder | None = None,
    store: PineconeStore | None = None,
    precomputed_scores: dict[UUID, float] | None = None,
) -> SummaryListResult:
    mode = vector_mode(embedder, store)
    scores = dict(precomputed_scores or {})
    term = (query.query or "").strip()
    if term and precomputed_scores is None and mode == "pinecone" and embedder and store:
        vec = await embedder.embed(clean_display(sanitize(term)), input_type="query")
        if vec is not None:
            hits = await store.query(
                owner,
                vector=vec,
                embedding_model=embedder.model,
                kind="summary",
                top_k=min(query.limit + 5, 30),
            )
            scores = {h.record_id: h.score for h in hits}
    stmt = select(ConversationSummary).where(ConversationSummary.user_id == owner)
    if term:
        pattern = f"%{term}%"
        if scores:
            stmt = stmt.where(
                or_(
                    ConversationSummary.conversation_id.in_(list(scores.keys())),
                    ConversationSummary.title.ilike(pattern),
                    ConversationSummary.summary_text.ilike(pattern),
                )
            )
        else:
            stmt = stmt.where(
                or_(
                    ConversationSummary.title.ilike(pattern),
                    ConversationSummary.summary_text.ilike(pattern),
                )
            )
    rows = (
        await db.scalars(stmt.order_by(ConversationSummary.updated_at.desc()).limit(query.limit))
    ).all()
    views = [_summary_view(r, score=scores.get(r.conversation_id)) for r in rows]
    if scores:
        views.sort(
            key=lambda v: (-(v.score if v.score is not None else -1.0), -v.updated_at.timestamp())
        )
    return SummaryListResult(summaries=views, vector_mode=mode)


async def delete_summary(
    db: AsyncSession,
    owner: UUID,
    conversation_id: UUID,
    *,
    store: PineconeStore | None = None,
) -> None:
    deleted = await db.scalar(
        delete(ConversationSummary)
        .where(
            ConversationSummary.user_id == owner,
            ConversationSummary.conversation_id == conversation_id,
        )
        .returning(ConversationSummary.conversation_id)
    )
    if deleted is None:
        raise HTTPException(404)
    await db.commit()
    if store is not None and store.enabled:
        await store.delete_ids(owner, [f"sum:{conversation_id}"])


async def retry_pending_vectors(
    db: AsyncSession,
    *,
    embedder: MemoryEmbedder | None,
    store: PineconeStore | None,
    limit: int = 20,
) -> int:
    """Retry unsynced memory/summary vectors strictly outside write locks."""
    if embedder is None or store is None or vector_mode(embedder, store) != "pinecone":
        return 0
    if embedder.circuit_open() or store.circuit_open():
        return 0
    now = datetime.now(UTC)
    settle_before = now - timedelta(seconds=30)
    failed_after = now - timedelta(hours=24)
    pending_memories = list(
        (
            await db.scalars(
                select(UserMemory)
                .where(
                    or_(
                        UserMemory.vector_status == "pending",
                        (UserMemory.vector_status == "failed")
                        & (UserMemory.updated_at >= failed_after),
                    ),
                    UserMemory.updated_at <= settle_before,
                )
                .order_by(UserMemory.updated_at.asc())
                .limit(limit)
            )
        ).all()
    )
    remaining = max(0, limit - len(pending_memories))
    pending_summaries: list[ConversationSummary] = []
    if remaining:
        pending_summaries = list(
            (
                await db.scalars(
                    select(ConversationSummary)
                    .where(
                        or_(
                            ConversationSummary.vector_status == "pending",
                            (ConversationSummary.vector_status == "failed")
                            & (ConversationSummary.updated_at >= failed_after),
                        ),
                        ConversationSummary.updated_at <= settle_before,
                    )
                    .order_by(ConversationSummary.updated_at.asc())
                    .limit(remaining)
                )
            ).all()
        )
    memory_jobs = [(row.user_id, _to_view(row)) for row in pending_memories]
    summary_jobs = [
        (row.user_id, row.conversation_id, row.title, row.summary_text, row.updated_at)
        for row in pending_summaries
    ]
    await db.commit()
    if not memory_jobs and not summary_jobs:
        return 0
    synced = 0
    for owner, view in memory_jobs:
        if embedder.circuit_open() or store.circuit_open():
            break
        await sync_memory_vector(db, owner, view, embedder=embedder, store=store)
        if view.vector_status == "synced":
            synced += 1
    for owner, cid, title, summary_text, updated_at in summary_jobs:
        if embedder.circuit_open() or store.circuit_open():
            break
        vec = await embedder.embed(f"{title}. {summary_text}", input_type="passage")
        status: VectorStatus = "failed"
        if vec is not None:
            ok = await store.upsert(
                owner,
                kind="summary",
                record_id=cid,
                values=vec,
                embedding_model=embedder.model,
                updated_ts=int(updated_at.timestamp()),
            )
            if ok:
                status = "synced"
                synced += 1
        await db.execute(
            update(ConversationSummary)
            .where(
                ConversationSummary.conversation_id == cid,
                ConversationSummary.user_id == owner,
                ConversationSummary.updated_at == updated_at,
            )
            .values(vector_status=status, embedding_model=embedder.model)
        )
        await db.commit()
    return synced
