from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import (
    Authenticated,
    ReadAuthenticated,
    ReadSession,
    Session,
    protected,
    read_protected,
)
from app.core.limits import require_password_limit
from app.guardrails.errors import Code, Denied
from app.schemas.cart import AccountAdd, CartView, ChangeItem
from app.services.cart import CartService

router = APIRouter(prefix="/api/cart", tags=["Cart"], dependencies=protected)
read_router = APIRouter(prefix="/api/cart", tags=["Cart"], dependencies=read_protected)


async def current_cart(request: Request, principal: Authenticated, db: Session) -> CartService:
    allowed = {"expected_version"} if request.method == "DELETE" else set()
    if (
        set(request.query_params) - allowed
        or len(request.query_params.getlist("expected_version")) > 1
    ):
        raise Denied(Code.VALIDATION_ERROR)
    return CartService(db, principal, request.app.state.settings, request.app.state.cart_clock)


async def current_cart_read(
    request: Request, principal: ReadAuthenticated, db: ReadSession
) -> CartService:
    if request.query_params:
        raise Denied(Code.VALIDATION_ERROR)
    return CartService(db, principal, request.app.state.settings, request.app.state.cart_clock)


Service = Annotated[CartService, Depends(current_cart)]
ReadService = Annotated[CartService, Depends(current_cart_read)]
ExpectedVersion = Annotated[int | None, Query(ge=0, le=2_147_483_647)]


@read_router.get("")
async def view_cart(service: ReadService) -> CartView:
    """Recalculate the active cart and report any current policy violations."""
    return await service.read()


@router.post("/items")
async def add_to_cart(data: AccountAdd, service: Service, request: Request) -> CartView:
    """Increment a line. Extra restrictions apply to this whole order."""
    if data.default_approval is not None:
        await require_password_limit(request, "/api/cart/default-approval:password")
    return await service.edit(
        data, approval=data.default_approval, passwords=request.app.state.passwords
    )


@router.patch("/items/{item_id}")
async def change_item(
    item_id: UUID, data: ChangeItem, service: Service, request: Request
) -> CartView:
    """Set the absolute quantity, replace the dish, or do both atomically."""
    if data.default_approval is not None:
        await require_password_limit(request, "/api/cart/default-approval:password")
    return await service.edit(
        data, item_id, approval=data.default_approval, passwords=request.app.state.passwords
    )


@router.delete("/items/{item_id}")
async def remove_item(
    item_id: UUID, service: Service, expected_version: ExpectedVersion = None
) -> CartView:
    return await service.remove(item_id, expected_version)


@router.delete("")
async def clear_cart(service: Service, expected_version: ExpectedVersion = None) -> CartView:
    """Remove all items while retaining applicable order restrictions."""
    return await service.remove(None, expected_version)
