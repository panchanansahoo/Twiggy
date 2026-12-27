"""Bounded MCP calls with metadata-only diagnostics and local output validation."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.agent.confirmation import Approval, Incoming

from pydantic import BaseModel, RootModel, ValidationError

from app.agent.mcp_client import MCPClient
from app.guardrails.errors import Code
from app.schemas.cart import CartView
from app.schemas.mcp_catalog import MenuResult, SearchResult
from app.schemas.memory import (
    ApplyProfileResult,
    ForgetInput,
    ForgetResult,
    MemoryListResult,
    MemoryQuery,
    MemoryView,
    ProfileUpdateProposal,
    RememberInput,
    SummaryListQuery,
    SummaryListResult,
)
from app.schemas.orders import PlaceResult, Preview
from app.schemas.preferences import AcceptUsual, History, Preferences, Suggestion, UsualQuery
from app.schemas.tracking import Tracking

READS = {
    "view_cart",
    "search_restaurants",
    "get_menu",
    "track_order",
    "get_order_history",
    "get_preferences",
    "get_usual_order",
    "recall_memories",
    "get_conversation_summaries",
}
CART_WRITES = {
    "add_to_cart",
    "replace_cart_item",
    "remove_from_cart",
    "update_cart_item",
    "clear_cart",
}


class PlacementResult(RootModel[PlaceResult]):
    pass


class Failure(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Attempt:
    name: str
    outcome: str
    duration_ms: int


class Executor:
    def __init__(self, client: MCPClient, limit: int):
        self.client = client
        self.limit = limit
        self.calls: list[Attempt] = []
        self.started: Callable[[str, int], None] | None = None
        self.changed: Callable[[CartView], None] | None = None
        self.report: Callable[[Attempt], None] | None = None

    async def _invoke[T: BaseModel](self, name: str, args: dict[str, Any], schema: type[T]) -> T:
        for attempt in range(2):
            if len(self.calls) >= self.limit:
                raise Failure("TOOL_LIMIT")
            if self.started:
                self.started(name, len(self.calls) + 1)
            started = monotonic()
            code = "TOOL_UNAVAILABLE"
            try:
                async with asyncio.timeout(self.client.timeout):
                    result = await self.client.invoke(name, args)
                payload = result.structuredContent
                if not isinstance(payload, dict):
                    raise Failure("INVALID_TOOL_RESULT")
                if result.isError:
                    code = Code(payload["error"]["code"]).value
                    raise Failure(code)
                value = schema.model_validate(payload)
                code = "OK"
                return value
            except Failure as exc:
                code = exc.code
                raise
            except (ValidationError, ValueError, TypeError, KeyError) as exc:
                code = "INVALID_TOOL_RESULT"
                raise Failure(code) from exc
            except Exception as exc:
                if name not in READS or attempt:
                    raise Failure(code) from exc
            finally:
                event = Attempt(name, code, int((monotonic() - started) * 1000))
                self.calls.append(event)
                if self.report:
                    self.report(event)
        raise Failure("TOOL_UNAVAILABLE")

    async def cart(self) -> CartView:
        return await self._invoke("view_cart", {}, CartView)

    async def edit(self, tool: str, args: dict[str, Any]) -> CartView:
        if tool not in CART_WRITES:
            raise Failure("ACTION_DENIED")
        cart = await self._invoke(tool, args, CartView)
        if self.changed:
            self.changed(cart)
        return cart

    async def preferences(self, meal: str | None = None) -> Preferences:
        return await self._invoke("get_preferences", {"meal": meal}, Preferences)

    async def usual(self, query: UsualQuery) -> Suggestion:
        return await self._invoke("get_usual_order", query.model_dump(mode="json"), Suggestion)

    async def history(self) -> History:
        return await self._invoke("get_order_history", {"limit": 5}, History)

    async def recall_memories(self, query: MemoryQuery) -> MemoryListResult:
        return await self._invoke(
            "recall_memories", query.model_dump(mode="json", exclude_none=True), MemoryListResult
        )

    async def remember_memory(self, data: RememberInput) -> MemoryView:
        return await self._invoke(
            "remember_memory", data.model_dump(mode="json", exclude_none=True), MemoryView
        )

    async def forget_memory(self, data: ForgetInput) -> ForgetResult:
        return await self._invoke(
            "forget_memory", data.model_dump(mode="json", exclude_none=True), ForgetResult
        )

    async def clear_all_memories(self) -> ForgetResult:
        return await self._invoke("clear_all_memories", {"confirm": True}, ForgetResult)

    async def apply_profile_preference(self, proposal: ProfileUpdateProposal) -> ApplyProfileResult:
        return await self._invoke(
            "apply_profile_preference",
            proposal.model_dump(mode="json", exclude_none=True),
            ApplyProfileResult,
        )

    async def conversation_summaries(self, query: SummaryListQuery) -> SummaryListResult:
        return await self._invoke(
            "get_conversation_summaries",
            query.model_dump(mode="json", exclude_none=True),
            SummaryListResult,
        )

    async def accept_meal(self, request: AcceptUsual) -> CartView:
        cart = await self._invoke("add_usual_to_cart", request.model_dump(mode="json"), CartView)
        if self.changed:
            self.changed(cart)
        return cart

    async def search(self, args: dict[str, Any]) -> SearchResult:
        return await self._invoke("search_restaurants", args, SearchResult)

    async def menu(self, restaurant_id: str, args: dict[str, Any]) -> MenuResult:
        return await self._invoke("get_menu", dict(args, restaurant_id=restaurant_id), MenuResult)

    async def order(self, order_id: str, *, cancel: bool) -> Tracking:
        return await self._invoke(
            "cancel_order" if cancel else "track_order", {"order_id": order_id}, Tracking
        )

    async def preview(self, version: int, key: str) -> Preview:
        return await self._invoke(
            "preview_order", {"expected_version": version, "idempotency_key": key}, Preview
        )

    async def decision(self, approval: "Approval", message: "Incoming") -> PlaceResult:
        # Independently recheck the original message at the only placement call site.
        arguments = approval.authorize(message)
        try:
            return (await self._invoke("place_order", arguments, PlacementResult)).root
        except Failure as exc:
            if exc.code in {"TOOL_UNAVAILABLE", "INVALID_TOOL_RESULT"}:
                raise Failure("OUTCOME_UNKNOWN") from exc
            raise
