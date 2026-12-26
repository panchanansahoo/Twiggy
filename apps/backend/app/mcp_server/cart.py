"""Cart adapters accept only client-editable fields. Default approvals stay on REST."""

from uuid import UUID

from app.schemas.cart import AddItem, CartView, ChangeItem, Conditions, Quantity, SourceId, Version
from app.schemas.identity import Input
from app.services.cart import CartService


class View(Input):
    pass


class Update(Conditions):
    item_id: UUID
    quantity: Quantity


class Replace(Conditions):
    item_id: UUID
    dish_id: SourceId
    quantity: Quantity | None = None


class Clear(Input):
    expected_version: Version | None = None


class Remove(Clear):
    item_id: UUID


async def add_to_cart(service: CartService, data: AddItem) -> CartView:
    return await service.edit(data)


async def view_cart(service: CartService, _data: View) -> CartView:
    return await service.read()


async def update_cart_item(service: CartService, data: Update) -> CartView:
    command = ChangeItem.model_validate(data.model_dump(exclude={"item_id"}))
    return await service.edit(command, data.item_id)


async def replace_cart_item(service: CartService, data: Replace) -> CartView:
    command = ChangeItem.model_validate(data.model_dump(exclude={"item_id"}, exclude_none=True))
    return await service.edit(command, data.item_id)


async def remove_from_cart(service: CartService, data: Remove) -> CartView:
    return await service.remove(data.item_id, data.expected_version)


async def clear_cart(service: CartService, data: Clear) -> CartView:
    return await service.remove(None, data.expected_version)
