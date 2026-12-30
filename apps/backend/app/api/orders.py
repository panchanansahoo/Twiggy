from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request

from app.api.cart import Service
from app.api.dependencies import protected
from app.core.limits import require_password_limit
from app.guardrails.errors import Code, Denied
from app.schemas.orders import AccountPlacement, PlaceResult, Preview, PreviewRequest
from app.services.orders import place_order, preview_order

router = APIRouter(prefix="/api/orders", tags=["Checkout"], dependencies=protected)


def request_key(
    request: Request,
    idempotency_key: Annotated[
        str | None, Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    ] = None,
) -> str | None:
    if len(request.headers.getlist("idempotency-key")) > 1:
        raise Denied(Code.VALIDATION_ERROR)
    return idempotency_key


Key = Annotated[str | None, Depends(request_key)]


@router.post("/preview")
async def preview(service: Service, key: Key, data: PreviewRequest | None = None) -> Preview:
    """Issue an owner-bound, expiring review for the current cart and delivery address."""
    return await preview_order(service, data or PreviewRequest(), key)


@router.post("/place")
async def place(
    request: Request, data: AccountPlacement, service: Service, key: Key
) -> PlaceResult:
    """Approve one stage or decline. Use a fresh idempotency key per decision."""
    if data.current_password is not None:
        await require_password_limit(request, "/api/orders/place:password")
    service.passwords = request.app.state.passwords
    return await place_order(service, data, key, current_password=data.current_password)
