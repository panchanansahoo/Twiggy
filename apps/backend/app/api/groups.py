"""Authenticated REST and SSE routes for collaborative group food ordering."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from app.api.dependencies import (
    Authenticated,
    ReadAuthenticated,
    ReadSession,
    Session,
    protected,
    read_protected,
)
from app.api.orders import Key
from app.core.config import Settings
from app.events.groups import stream as group_stream
from app.schemas.groups import (
    GroupCreate,
    GroupInviteCreated,
    GroupItemAdd,
    GroupItemUpdate,
    GroupPlacement,
    GroupPreview,
    GroupPreviewRequest,
    GroupRestaurantSelect,
    GroupSummary,
    GroupUpdate,
    GroupVersionRequest,
    GroupView,
    InviteCreate,
    InviteJoin,
)
from app.schemas.orders import PlaceResult
from app.services import groups

router = APIRouter(prefix="/api/groups", tags=["Groups"], dependencies=protected)
read_router = APIRouter(prefix="/api/groups", tags=["Groups"], dependencies=read_protected)
ExpectedVersion = Annotated[int | None, Query(ge=1, le=2_147_483_647)]


def _config(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


@read_router.get("")
async def list_all(
    request: Request, user: ReadAuthenticated, db: ReadSession
) -> list[GroupSummary]:
    return await groups.list_groups(db, _config(request), user)


@router.post("", status_code=201)
async def create(
    data: GroupCreate, request: Request, user: Authenticated, db: Session
) -> GroupView:
    return await groups.create_group(db, _config(request), user, data)


@router.post("/join")
async def join(data: InviteJoin, request: Request, user: Authenticated, db: Session) -> GroupView:
    return await groups.join_group(db, _config(request), user, data.token.get_secret_value())


@read_router.get("/{group_id}")
async def get(
    group_id: UUID, request: Request, user: ReadAuthenticated, db: ReadSession
) -> GroupView:
    return await groups.get_group(db, _config(request), user, group_id)


@router.patch("/{group_id}")
async def update(
    group_id: UUID, data: GroupUpdate, request: Request, user: Authenticated, db: Session
) -> GroupView:
    return await groups.update_group(db, _config(request), user, group_id, data)


@router.put("/{group_id}/restaurant")
async def select_restaurant(
    group_id: UUID,
    data: GroupRestaurantSelect,
    request: Request,
    user: Authenticated,
    db: Session,
) -> GroupView:
    return await groups.select_restaurant(db, _config(request), user, group_id, data)


@router.post("/{group_id}/invites", status_code=201)
async def create_invite(
    group_id: UUID, data: InviteCreate, user: Authenticated, db: Session
) -> GroupInviteCreated:
    return await groups.create_invite(db, user, group_id, data)


@router.delete("/{group_id}/invites/{invite_id}")
async def revoke_invite(
    group_id: UUID, invite_id: UUID, request: Request, user: Authenticated, db: Session
) -> GroupView:
    return await groups.revoke_invite(db, _config(request), user, group_id, invite_id)


@router.delete("/{group_id}/members/{member_id}")
async def remove_member(
    group_id: UUID, member_id: UUID, request: Request, user: Authenticated, db: Session
) -> GroupView:
    return await groups.remove_member(db, _config(request), user, group_id, member_id)


@router.post("/{group_id}/items")
async def add_item(
    group_id: UUID, data: GroupItemAdd, request: Request, user: Authenticated, db: Session
) -> GroupView:
    return await groups.add_item(db, _config(request), user, group_id, data)


@router.patch("/{group_id}/items/{item_id}")
async def update_item(
    group_id: UUID,
    item_id: UUID,
    data: GroupItemUpdate,
    request: Request,
    user: Authenticated,
    db: Session,
) -> GroupView:
    return await groups.update_item(db, _config(request), user, group_id, item_id, data)


@router.delete("/{group_id}/items/{item_id}")
async def remove_item(
    group_id: UUID,
    item_id: UUID,
    request: Request,
    user: Authenticated,
    db: Session,
    expected_version: ExpectedVersion = None,
) -> GroupView:
    return await groups.remove_item(db, _config(request), user, group_id, item_id, expected_version)


@router.post("/{group_id}/lock")
async def lock(
    group_id: UUID,
    request: Request,
    user: Authenticated,
    db: Session,
    data: GroupVersionRequest | None = None,
) -> GroupView:
    return await groups.set_lock(
        db,
        _config(request),
        user,
        group_id,
        locked=True,
        expected_version=data.expected_version if data else None,
    )


@router.post("/{group_id}/unlock")
async def unlock(
    group_id: UUID,
    request: Request,
    user: Authenticated,
    db: Session,
    data: GroupVersionRequest | None = None,
) -> GroupView:
    return await groups.set_lock(
        db,
        _config(request),
        user,
        group_id,
        locked=False,
        expected_version=data.expected_version if data else None,
    )


@router.post("/{group_id}/close")
async def close(group_id: UUID, request: Request, user: Authenticated, db: Session) -> GroupView:
    return await groups.close_group(db, _config(request), user, group_id)


@router.post("/{group_id}/preview")
async def preview(
    group_id: UUID,
    request: Request,
    user: Authenticated,
    db: Session,
    data: GroupPreviewRequest | None = None,
) -> GroupPreview:
    return await groups.preview_group(
        db,
        _config(request),
        user,
        group_id,
        expected_version=data.expected_version if data else None,
    )


@router.post("/{group_id}/place")
async def place(
    group_id: UUID,
    data: GroupPlacement,
    request: Request,
    user: Authenticated,
    db: Session,
    key: Key,
) -> PlaceResult:
    return await groups.place_group_order(
        db,
        _config(request),
        user,
        group_id,
        data.confirmation_id.get_secret_value(),
        data.action,
        data.challenge_id.get_secret_value() if data.challenge_id else None,
        data.approved_total_paise,
        key,
    )


@router.get(
    "/{group_id}/events",
    response_class=StreamingResponse,
    response_model=None,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def events(
    group_id: UUID, request: Request, user: Authenticated, db: Session
) -> StreamingResponse:
    initial = await groups.get_group(db, _config(request), user, group_id)
    await db.commit()
    return StreamingResponse(
        group_stream(request, user, group_id, initial),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
    )
