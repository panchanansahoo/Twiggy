from uuid import UUID

from app.guardrails.errors import Code, Denied
from app.models.commerce import Cart


def require_owner(owner: UUID, cart: Cart, expected_version: int | None) -> None:
    if owner != cart.user_id or cart.status != "active":
        raise Denied(Code.NOT_FOUND)
    if expected_version is not None and expected_version != cart.version:
        raise Denied(Code.CART_VERSION_CONFLICT, current_version=cart.version)
