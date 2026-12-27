"""Only the chat HTTP host reads conversation storage. Never hold a pool slot across MCP."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.state import Memory, Reply
from app.agent.tool_executor import Attempt
from app.core.observability import request_id
from app.models.conversation import Conversation, Message, ToolCallLog
from app.schemas.chat import Entry, History, Summary


async def owned(db: AsyncSession, owner: UUID, cid: UUID, *, lock: bool = False) -> Conversation:
    stmt = select(Conversation).where(Conversation.user_id == owner, Conversation.id == cid)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    row = await db.scalar(stmt)
    if not row:
        raise HTTPException(404)
    return row


async def reserve(db: AsyncSession, owner: UUID, cid: UUID | None, claim: UUID) -> Conversation:
    now = datetime.now(UTC)
    if cid:
        row = await owned(db, owner, cid, lock=True)
        if row.claim:
            if row.updated_at > now - timedelta(seconds=90):
                raise HTTPException(409)
            # A crashed turn may have committed. Retire any previous approval.
            row.sealed_approval = None
    else:
        row = Conversation(user_id=owner)
        db.add(row)
    row.updated_at = now
    row.claim = claim
    await db.commit()
    return row


async def save(
    db: AsyncSession, m: Memory, reply: Reply, text: str, blob: bytes | None, calls: list[Attempt]
) -> None:
    last_seq = (
        select(func.coalesce(func.max(Message.sequence), 0))
        .where(Message.conversation_id == Conversation.id)
        .scalar_subquery()
    )
    result = (
        await db.execute(
            select(Conversation, last_seq)
            .where(
                Conversation.user_id == m.authenticated_user,
                Conversation.id == m.conversation_id,
            )
            .with_for_update(of=Conversation)
            .execution_options(populate_existing=True)
        )
    ).one_or_none()
    if result is None:
        raise HTTPException(404)
    row, seq = result
    if row.claim != reply.message_id:
        raise HTTPException(409)
    db.add_all(
        [
            Message(conversation_id=row.id, sequence=seq + 1, role="user", content=text),
            Message(
                id=reply.message_id,
                conversation_id=row.id,
                sequence=seq + 2,
                role="assistant",
                content=reply.message,
                payload=reply.model_dump(
                    mode="json", exclude={"conversation_id", "message_id", "message"}
                ),
            ),
        ]
    )
    for call in calls:
        db.add(
            ToolCallLog(
                user_id=row.user_id,
                conversation_id=row.id,
                request_id=request_id.get(),
                tool_name=call.name,
                outcome_code=call.outcome,
                duration_ms=call.duration_ms,
            )
        )
    row.checkpoint = m.model_dump(mode="json", exclude_computed_fields=True)
    row.sealed_approval = blob
    row.updated_at = datetime.now(UTC)
    row.claim = None
    await db.commit()


def summarize(c: Conversation) -> Summary:
    return Summary(conversation_id=c.id, created_at=c.created_at, updated_at=c.updated_at)


async def recent(db: AsyncSession, owner: UUID, limit: int, offset: int) -> list[Summary]:
    rows = await db.execute(
        select(Conversation.id, Conversation.created_at, Conversation.updated_at)
        .where(Conversation.user_id == owner)
        .order_by(Conversation.updated_at.desc(), Conversation.id)
        .limit(limit)
        .offset(offset)
    )
    return [
        Summary(conversation_id=cid, created_at=created, updated_at=updated)
        for cid, created, updated in rows
    ]


async def history(db: AsyncSession, owner: UUID, cid: UUID, limit: int, offset: int) -> History:
    meta = (
        await db.execute(
            select(
                Conversation.id,
                Conversation.created_at,
                Conversation.updated_at,
                Conversation.claim,
                Conversation.sealed_approval.is_not(None),
                Conversation.checkpoint["pending_confirmation"].astext,
            ).where(Conversation.user_id == owner, Conversation.id == cid)
        )
    ).one_or_none()
    if meta is None:
        raise HTTPException(404)
    conv_id, created_at, updated_at, claim, has_approval, pending_id = meta
    entries = await db.scalars(
        select(Message)
        .where(Message.conversation_id == conv_id)
        .order_by(Message.sequence.desc())
        .limit(limit)
        .offset(offset)
    )
    messages = [
        Entry(
            message_id=e.id,
            role=e.role,
            message=e.content,
            sequence=e.sequence,
            created_at=e.created_at,
            data=e.payload,
        )
        for e in entries
    ]
    pending = pending_id if has_approval and claim is None else None
    return History(
        conversation_id=conv_id,
        created_at=created_at,
        updated_at=updated_at,
        messages=messages[::-1],
        pending_confirmation=pending,
        in_progress=claim is not None,
    )


async def abandon(db: AsyncSession, owner: UUID, cid: UUID, claim: UUID) -> None:
    """An interrupted turn must never reactivate the preceding checkout prompt."""
    row = await owned(db, owner, cid, lock=True)
    if row.claim == claim:
        row.claim = None
        row.sealed_approval = None
        row.updated_at = datetime.now(UTC)
    await db.commit()
