"""Owner-scoped cart transactions for REST and MCP. Checkout retains the same locks."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import Passwords
from app.guardrails.budget import quantity
from app.guardrails.errors import Code, Denied
from app.guardrails.policies import tighten
from app.integrations.embeddings import MemoryEmbedder
from app.integrations.vector_store import PineconeStore
from app.models.commerce import Cart, CartItem
from app.models.identity import User
from app.repositories.cart import Basket, Catalog, catalog, load, load_read
from app.schemas.cart import AddItem, CartView, ChangeItem, DefaultApproval
from app.services.auth import Principal
from app.services.cart_quote import Line, Quote, quote


def utc_now() -> datetime:
    return datetime.now(UTC)


def contents(basket: Basket) -> dict[UUID, Line]:
    return {key: Line(item.dish_id, item.quantity) for key, item in basket.rows.items()}


def propose(
    basket: Basket, records: Catalog, command: AddItem | ChangeItem, line_id: UUID | None
) -> dict[UUID, Line]:
    lines = contents(basket)
    target = records.candidate
    if isinstance(command, AddItem):
        if target is None:
            raise Denied(Code.NOT_FOUND)
        existing = next((k for k, v in lines.items() if v.dish_id == target), None)
        old = lines[existing].quantity if existing else 0
        lines[existing or uuid4()] = Line(target, quantity(old + quantity(command.quantity)))
    else:
        if line_id is None or line_id not in lines:
            raise Denied(Code.NOT_FOUND)
        prev = lines[line_id]
        new_id = target or prev.dish_id
        count = prev.quantity if command.quantity is None else quantity(command.quantity)
        # A replacement into an existing line combines quantities atomically.
        duplicate = next(
            (k for k, v in lines.items() if k != line_id and v.dish_id == new_id), None
        )
        if duplicate:
            lines.pop(line_id)
            lines[duplicate] = Line(new_id, quantity(count + lines[duplicate].quantity))
        else:
            lines[line_id] = Line(new_id, count)
    if target and basket.cart.restaurant_id not in (
        None,
        records.dishes[target].dish.restaurant_id,
    ):
        raise Denied(Code.RESTAURANT_CONFLICT)
    return lines


@dataclass
class CartService:
    db: AsyncSession
    owner: Principal
    config: Settings
    clock: Callable[[], datetime] = utc_now
    embedder: MemoryEmbedder | None = None
    vector_store: PineconeStore | None = None
    passwords: Passwords | None = None

    async def _load(
        self,
        expected_version: int | None,
        source_id: str | None = None,
        item_id: UUID | None = None,
    ) -> tuple[Basket, Catalog]:
        basket = await load(self.db, self.owner.user_id, expected_version)
        if item_id and item_id not in basket.rows:
            raise Denied(Code.NOT_FOUND)
        records = await catalog(self.db, {v.dish_id for v in basket.rows.values()}, source_id)
        return basket, records

    async def price(
        self, basket: Basket, records: Catalog, lines: dict[UUID, Line], *, editing: bool
    ) -> Quote:
        return await quote(
            self.db,
            self.config,
            basket,
            records,
            lines,
            basket.cart.version + int(editing),
            self.owner.is_evaluation,
            self.clock(),
        )

    async def read(self) -> CartView:
        instant = self.clock()
        basket, records, venue_open = await load_read(self.db, self.owner.user_id, instant)
        return (
            await quote(
                self.db,
                self.config,
                basket,
                records,
                contents(basket),
                basket.cart.version,
                self.owner.is_evaluation,
                instant,
                venue_open=venue_open,
            )
        ).view

    async def preview(self, expected_version: int | None = None) -> tuple[Basket, Quote]:
        """Fresh eligibility check. The calling transaction retains all locks."""
        basket, records = await self._load(expected_version)
        if not basket.rows:
            raise Denied(Code.EMPTY_CART)
        result = await self.price(basket, records, contents(basket), editing=False)
        if result.view.violations:
            raise Denied(result.view.violations[0], total_paise=result.view.total_paise)
        if basket.address_id is None or result.view.eta_minutes is None:
            raise Denied(Code.LOCATION_REQUIRED)
        return basket, result

    async def _approve(
        self,
        basket: Basket,
        result: Quote,
        approval: DefaultApproval,
        passwords: Passwords | None,
        expected: int | None,
    ) -> None:
        if (
            self.owner.is_evaluation
            or passwords is None
            or expected is None
            or result.view.violations != [Code.DEFAULT_BUDGET_APPROVAL_REQUIRED]
            or approval.total_paise != result.view.total_paise
        ):
            raise Denied(Code.INVALID_APPROVAL)
        encoded = await self.db.scalar(
            select(User.password_hash).where(User.id == self.owner.user_id)
        )
        if not await passwords.matches(approval.current_password, encoded):
            raise Denied(Code.INVALID_APPROVAL)
        basket.cart.default_approval_digest = result.terms_digest
        result.view.violations.clear()

    async def edit(
        self,
        command: AddItem | ChangeItem,
        item_id: UUID | None = None,
        *,
        approval: DefaultApproval | None = None,
        passwords: Passwords | None = None,
    ) -> CartView:
        basket, records = await self._load(command.expected_version, command.dish_id, item_id)
        cart = basket.cart
        tightened = tighten(
            cart, command.order_budget, command.additional_allergens, command.additional_diet
        )
        try:
            lines = propose(basket, records, command, item_id)
            result = await self.price(basket, records, lines, editing=True)
            if (
                result.view.violations
                and result.view.violations[0] != Code.DEFAULT_BUDGET_APPROVAL_REQUIRED
            ):
                raise Denied(result.view.violations[0], total_paise=result.view.total_paise)
            if approval:
                await self._approve(basket, result, approval, passwords, command.expected_version)
            elif result.view.violations:
                raise Denied(result.view.violations[0], total_paise=result.view.total_paise)
            else:
                cart.default_approval_digest = None
        except Denied as error:
            # A refused dish never enters the cart. Valid tighter restrictions
            # survive the refusal so a later request cannot omit them to bypass it.
            if tightened:
                cart.version += 1
                cart.default_approval_digest = None
                self.db.add(cart)
                await self.db.commit()
            error.details["current_version"] = cart.version
            raise
        await self.save(basket, lines, result)
        return result.view

    async def remove(self, item_id: UUID | None, expected_version: int | None) -> CartView:
        basket, records = await self._load(expected_version, item_id=item_id)
        if not basket.rows:
            return (await self.price(basket, records, {}, editing=False)).view
        lines = contents(basket)
        if item_id is None:
            lines.clear()
        else:
            del lines[item_id]
        result = await self.price(basket, records, lines, editing=True)
        basket.cart.default_approval_digest = None
        await self.save(basket, lines, result)
        return result.view

    async def save(self, basket: Basket, lines: dict[UUID, Line], result: Quote) -> None:
        cart = basket.cart
        for key, original in basket.rows.items():
            if key not in lines:
                await self.db.delete(original)
        if not lines:
            # Old confirmations may still reference this cart and restaurant.
            cart.status = "abandoned"
            await self.db.flush()
            cart = Cart(
                user_id=cart.user_id,
                status="active",
                extra_diet=cart.extra_diet,
                extra_allergens=cart.extra_allergens,
                spend_limit_paise=cart.spend_limit_paise,
            )
        cart.version = result.view.version
        cart.restaurant_id = result.restaurant_id
        self.db.add(cart)
        await self.db.flush()
        result.view.cart_id = cart.id
        for key, line in lines.items():
            row = basket.rows.get(key)
            if row is None:
                row = CartItem(id=key, cart_id=cart.id, restaurant_id=result.restaurant_id)
                self.db.add(row)
            row.dish_id = line.dish_id
            row.quantity = line.quantity
        await self.db.commit()
