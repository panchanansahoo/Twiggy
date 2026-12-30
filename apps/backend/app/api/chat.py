"""The authenticated HTTP host owns persistence and passes only a scoped MCP client."""

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import Annotated
from uuid import UUID, uuid4

from anyio import CancelScope
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import SecretStr

from app.agent import memory, memory_parser, planner
from app.agent.confirmation import Incoming
from app.agent.graph import Turn, run_turn
from app.agent.mcp_client import MCPClient
from app.agent.state import Memory, Metrics, Reply
from app.agent.tool_executor import Executor
from app.api.dependencies import Authenticated, ReadAuthenticated, ReadSession, Session
from app.core.config import Settings
from app.core.observability import logger
from app.events.chat import ChatStream
from app.repositories import conversations
from app.schemas.chat import Chat, History, Summary
from app.services import memories

_SKIP_LEARN_INTENTS = frozenset(
    {"confirm", "reject", "remember_soft", "remember_profile", "forget", "forget_all", "recall"}
)

router = APIRouter(prefix="/api", tags=["Genie"])
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=2147483647)]


@router.post("/chat", response_model=Reply)
async def chat(
    body: Chat, request: Request, user: Authenticated, db: Session
) -> Reply | StreamingResponse:
    return await _turn(body, request, user, db, sse=False)


@router.post(
    "/chat/stream",
    response_class=StreamingResponse,
    response_model=None,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def chat_stream(
    body: Chat, request: Request, user: Authenticated, db: Session
) -> StreamingResponse:
    result = await _turn(body, request, user, db, sse=True)
    assert isinstance(result, StreamingResponse)
    return result


async def _turn(
    body: Chat, request: Request, user: Authenticated, db: Session, *, sse: bool
) -> Reply | StreamingResponse:
    app = request.app.state
    settings: Settings = app.settings
    prompt = uuid4()
    row = await conversations.reserve(db, user.user_id, body.conversation_id, prompt)
    m = (
        Memory.model_validate(row.checkpoint)
        if row.checkpoint
        else Memory(authenticated_user=user.user_id, conversation_id=row.id)
    )
    if m.authenticated_user != user.user_id or m.conversation_id != row.id:
        raise HTTPException(404)
    text = memory.sanitize(body.message.strip())
    key = memory.cipher(settings.effective_approval_seal_secret, user.user_id, row.id)
    vault = memory.restore(m, key, row.sealed_approval, ttl=settings.confirmation_ttl_seconds)
    client = getattr(app, "genie_client_factory", MCPClient)(
        app.genie_mcp_port,
        SecretStr(request.headers["authorization"]),
        settings.genie_timeout_seconds,
        asgi_app=request.app,
    )
    turn = Turn(
        Incoming(user.user_id, row.id, text, body.reply_to, body.input_mode, body.language),
        prompt,
        vault,
        Executor(client, settings.genie_tool_limit),
        app.genie_provider,
        Metrics(),
    )

    async def finish() -> Reply:
        try:
            async with asyncio.timeout(65), client:
                reply = await run_turn(m, turn)
        except TimeoutError:
            vault.reset(m)
            reply = Reply(
                conversation_id=row.id,
                message_id=prompt,
                intent="unknown",
                message="The turn timed out. Check your cart or orders before retrying.",
                kind="error",
                errors=["TURN_TIMEOUT"],
                metrics=turn.metrics,
            )
        await conversations.save(db, m, reply, text, memory.seal(vault, key), turn.tools.calls)
        if text != "[credential removed]" and reply.kind != "error":
            try:
                async with app.database.sessions() as mem_db:
                    embedder = app.memory_embedder
                    store = app.memory_vectors
                    if reply.intent != "forget_all" and reply.kind != "memory_cleared":
                        (
                            title,
                            summary_text,
                            last_intent,
                            last_cuisine,
                            last_rid,
                            last_rname,
                            last_dishes,
                            order_id,
                        ) = memory_parser.build_summary(m, reply.kind)
                        await memories.upsert_summary(
                            mem_db,
                            user.user_id,
                            row.id,
                            title=title,
                            summary_text=summary_text,
                            last_intent=last_intent,
                            last_cuisine=last_cuisine,
                            last_restaurant_id=last_rid,
                            last_restaurant_name=last_rname,
                            last_dish_ids=last_dishes,
                            order_placed_id=order_id,
                            embedder=embedder,
                            store=store,
                        )
                    if (
                        reply.intent not in _SKIP_LEARN_INTENTS
                        and not memory_parser.is_memory_injection(text)
                        and not planner.is_blocked_instruction(
                            text.replace("don't like", "dislike")
                        )
                    ):
                        signals = memory_parser.extract_soft_signals(text, conversation_id=row.id)
                        for sig in signals:
                            view, pruned = await memories.upsert_memory(
                                mem_db,
                                user.user_id,
                                sig,
                                embedder=embedder,
                                store=store,
                            )
                            await mem_db.commit()
                            await memories.sync_memory_vector(
                                mem_db,
                                user.user_id,
                                view,
                                embedder=embedder,
                                store=store,
                                pruned_ids=pruned,
                            )
            except Exception as exc:
                logger.warning("memory.post_turn_failed", extra={"error_type": type(exc).__name__})
        return reply

    async def abandon() -> None:
        await db.rollback()
        async with app.database.sessions() as cleanup:
            await conversations.abandon(cleanup, user.user_id, m.conversation_id, prompt)

    if sse:
        events = ChatStream(m.conversation_id, prompt, turn.tools)
        return StreamingResponse(
            events.frames(finish, abandon),
            media_type="text/event-stream",
            headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store, no-transform"},
        )

    if "application/x-ndjson" not in request.headers.get("accept", ""):
        return await finish()

    async def stream() -> AsyncIterator[str]:
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        saved = False
        turn.tools.report = lambda event: queue.put_nowait(json.dumps({"tool": asdict(event)}))

        async def produce() -> None:
            nonlocal saved
            try:
                result = await finish()
                saved = True
                # The full response must be validated and committed before display.
                for line in result.message.splitlines(keepends=True):
                    queue.put_nowait(json.dumps({"delta": line}))
                queue.put_nowait(json.dumps({"reply": result.model_dump(mode="json")}))
            except Exception as exc:
                logger.error("genie.turn_failed", extra={"error_type": type(exc).__name__})
                queue.put_nowait(json.dumps({"error": "TURN_INTERRUPTED"}))
            finally:
                queue.put_nowait(None)

        task = asyncio.create_task(produce())
        try:
            while (frame := await queue.get()) is not None:
                yield frame + chr(10)
        finally:
            with CancelScope(shield=True):
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                if not saved:
                    await abandon()

    return StreamingResponse(
        stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )


@router.get("/conversations")
async def conversations_list(
    user: ReadAuthenticated, db: ReadSession, limit: Limit = 30, offset: Offset = 0
) -> list[Summary]:
    return await conversations.recent(db, user.user_id, limit, offset)


@router.get("/conversations/{id}")
async def conversation(
    id: UUID, user: ReadAuthenticated, db: ReadSession, limit: Limit = 100, offset: Offset = 0
) -> History:
    return await conversations.history(db, user.user_id, id, limit, offset)
