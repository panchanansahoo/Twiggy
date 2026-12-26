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
    row = await owned(db, m.authenticated_user, m.conversation_id, lock=True)
    if row.claim != reply.message_id:
        raise HTTPException(409)
    previous = await db.scalar(
        select(func.max(Message.sequence)).where(Message.conversation_id == row.id)
    )
    seq = previous or 0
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
    rows = await db.scalars(
        select(Conversation)
        .where(Conversation.user_id == owner)
        .order_by(Conversation.updated_at.desc(), Conversation.id)
        .limit(limit)
        .offset(offset)
    )
    return [summarize(c) for c in rows]


async def history(db: AsyncSession, owner: UUID, cid: UUID, limit: int, offset: int) -> History:
    row = await owned(db, owner, cid)
    entries = await db.scalars(
        select(Message)
        .where(Message.conversation_id == row.id)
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
    pending = None
    if row.sealed_approval and not row.claim and row.checkpoint:
        pending = row.checkpoint.get("pending_confirmation")
    return History(
        **summarize(row).model_dump(),
        messages=messages[::-1],
        pending_confirmation=pending,
        in_progress=row.claim is not None,
    )


async def abandon(db: AsyncSession, owner: UUID, cid: UUID, claim: UUID) -> None:
    """An interrupted turn must never reactivate the preceding checkout prompt."""
    row = await owned(db, owner, cid, lock=True)
    if row.claim == claim:
        row.claim = None
        row.sealed_approval = None
        row.updated_at = datetime.now(UTC)
    await db.commit()
