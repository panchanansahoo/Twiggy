"""One authenticated POST streams one turn. Only committed replies carry decisions."""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import asdict
from typing import Any, Literal
from uuid import UUID

from anyio import CancelScope

from app.agent.state import Reply
from app.agent.tool_executor import Attempt, Executor
from app.core.observability import logger
from app.schemas.cart import CartView

Event = Literal[
    "message_start",
    "assistant_delta",
    "tool_started",
    "tool_completed",
    "tool_failed",
    "restaurant_results",
    "dish_results",
    "cart_updated",
    "clarification_required",
    "order_preview",
    "confirmation_required",
    "additional_confirmation_required",
    "order_placed",
    "order_status_changed",
    "error",
    "message_end",
]


class ChatStream:
    def __init__(self, conversation: UUID, message: UUID, tools: Executor):
        self.queue: asyncio.Queue[str | None] = asyncio.Queue()
        self.conversation = str(conversation)
        self.message = str(message)
        self.sequence = 0
        self.saved = False
        self.tools = tools
        tools.started = self.started
        tools.report = self.finished
        tools.changed = self.changed

    def emit(self, name: Event, data: dict[str, Any]) -> None:
        self.sequence += 1
        envelope = json.dumps(
            {"conversation_id": self.conversation, "message_id": self.message, "data": data},
            ensure_ascii=False,
            allow_nan=False,
        )
        self.queue.put_nowait(
            f"id: {self.message}:{self.sequence}\nevent: {name}\ndata: {envelope}\n\n"
        )

    def started(self, name: str, attempt: int) -> None:
        self.emit("tool_started", {"name": name, "attempt": attempt})

    def finished(self, event: Attempt) -> None:
        self.emit(
            "tool_completed" if event.outcome == "OK" else "tool_failed",
            {"attempt": len(self.tools.calls), **asdict(event)},
        )

    def changed(self, cart: CartView) -> None:
        # The MCP write has committed independently of the conversation checkpoint.
        self.emit("cart_updated", {"cart": cart.model_dump(mode="json")})

    def committed(self, result: Reply) -> None:
        payload = result.model_dump(mode="json")
        data = payload["data"]
        for line in result.message.splitlines(keepends=True):
            self.emit("assistant_delta", {"text": line})
        if dishes := data.get("dishes"):
            venues = {
                dish["restaurant_id"]: {
                    "restaurant_id": dish["restaurant_id"],
                    "name": dish["restaurant"],
                    "cuisine": dish["cuisine"],
                }
                for dish in dishes
            }
            self.emit("restaurant_results", {"restaurants": list(venues.values())})
            self.emit("dish_results", {"dishes": dishes})
        match result.kind:
            case "clarification":
                self.emit("clarification_required", {"question": result.message})
            case "preview":
                self.emit("order_preview", data)
                self.emit(
                    "confirmation_required",
                    {
                        "expires_at": data["expires_at"],
                        "total_paise": data["total_paise"],
                        "cart_version": data["cart_version"],
                    },
                )
            case "second_approval":
                self.emit("additional_confirmation_required", data)
            case "placed":
                self.emit("order_placed", data)
                self.emit("cart_updated", {"refresh": True})
            case "tracking":
                self.emit("order_status_changed", data["history"][-1])
            case "error":
                self.emit(
                    "error",
                    {
                        "code": result.errors[-1] if result.errors else "TURN_FAILED",
                        "message": result.message,
                    },
                )
        self.emit("message_end", {"committed": True, "reply": payload})

    async def frames(
        self, finish: Callable[[], Awaitable[Reply]], abandon: Callable[[], Awaitable[None]]
    ) -> AsyncIterator[str]:
        async def produce() -> None:
            try:
                result = await finish()
                self.saved = True
                self.committed(result)
            except Exception as exc:
                logger.error("genie.turn_failed", extra={"error_type": type(exc).__name__})
                self.emit("error", {"code": "TURN_INTERRUPTED"})
                self.emit("message_end", {"committed": False})
            finally:
                self.queue.put_nowait(None)

        self.emit("message_start", {})
        task = asyncio.create_task(produce())
        try:
            while True:
                try:
                    frame = await asyncio.wait_for(self.queue.get(), 10)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if frame is None:
                    break
                yield frame
        finally:
            # Starlette cancels the iterator on disconnect. Stop work and release
            # only this claim, even if the client left midway through a tool.
            with CancelScope(shield=True):
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                if not self.saved:
                    await abandon()
