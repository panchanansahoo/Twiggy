"""Owner-scoped REST API for soft preference memories and sanitized thread summaries."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.dependencies import Authenticated, ReadAuthenticated, ReadSession, Session
from app.schemas.memory import (
    ForgetResult,
    MemoryCategory,
    MemoryCreate,
    MemoryListResult,
    MemoryPatch,
    MemoryQuery,
    MemoryView,
    SummaryListQuery,
    SummaryListResult,
)
from app.services import memories

router = APIRouter(prefix="/api", tags=["Memory"])


@router.get("/memories")
async def get_memories(
    request: Request,
    principal: ReadAuthenticated,
    db: ReadSession,
    source: Literal["all", "explicit", "inferred"] = "all",
    category: MemoryCategory | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    include_summaries: bool = False,
) -> MemoryListResult:
    state = request.app.state
    return await memories.list_memories(
        db,
        principal.user_id,
        MemoryQuery(source=source, category=category, query=q, limit=limit),
        embedder=state.memory_embedder,
        store=state.memory_vectors,
        include_summaries=include_summaries,
    )


@router.post("/memories", status_code=201)
async def create_memory(
    data: MemoryCreate,
    request: Request,
    principal: Authenticated,
    db: Session,
) -> MemoryView:
    state = request.app.state
    return await memories.create_explicit(
        db,
        principal.user_id,
        data,
        embedder=state.memory_embedder,
        store=state.memory_vectors,
    )


@router.patch("/memories/{memory_id}")
async def update_memory(
    memory_id: UUID,
    data: MemoryPatch,
    request: Request,
    principal: Authenticated,
    db: Session,
) -> MemoryView:
    state = request.app.state
    return await memories.patch_memory(
        db,
        principal.user_id,
        memory_id,
        data,
        embedder=state.memory_embedder,
        store=state.memory_vectors,
    )


@router.delete("/memories/{memory_id}")
async def remove_memory(
    memory_id: UUID,
    request: Request,
    principal: Authenticated,
    db: Session,
) -> ForgetResult:
    return await memories.delete_memory_by_id(
        db,
        principal.user_id,
        memory_id,
        store=request.app.state.memory_vectors,
    )


@router.delete("/memories")
async def clear_memories(
    request: Request,
    principal: Authenticated,
    db: Session,
    confirm: bool = False,
) -> dict[str, int]:
    if not confirm:
        raise HTTPException(422)
    deleted = await memories.clear_all_memories(
        db,
        principal.user_id,
        store=request.app.state.memory_vectors,
    )
    return {"deleted": deleted}


@router.get("/conversations/summaries")
async def get_conversation_summaries(
    request: Request,
    principal: ReadAuthenticated,
    db: ReadSession,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=30)] = 10,
) -> SummaryListResult:
    state = request.app.state
    return await memories.list_summaries(
        db,
        principal.user_id,
        SummaryListQuery(limit=limit, query=q),
        embedder=state.memory_embedder,
        store=state.memory_vectors,
    )


@router.delete("/conversations/{conversation_id}/summary", status_code=204)
async def remove_conversation_summary(
    conversation_id: UUID,
    request: Request,
    principal: Authenticated,
    db: Session,
) -> None:
    await memories.delete_summary(
        db,
        principal.user_id,
        conversation_id,
        store=request.app.state.memory_vectors,
    )
