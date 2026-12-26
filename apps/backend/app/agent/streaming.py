"""Render complete validated responses. Never stream speculative token text or secrets."""

from collections.abc import Iterator
from typing import Any

from app.agent.state import Choice
from app.schemas.cart import CartView
from app.schemas.orders import Preview


def money(paise: int) -> str:
    amount, fraction = divmod(paise, 100)
    return f"₹{amount:,}" + (f".{fraction:02}" if fraction else "")


def lines(view: CartView | Preview) -> Iterator[str]:
    if view.restaurant:
        yield view.restaurant.name
    for i, item in enumerate(view.items, 1):
        yield f"{i}. {item.quantity} × {item.name} at {money(item.unit_price_paise)} = " + money(
            item.line_total_paise
        )
    yield f"Subtotal {money(view.subtotal_paise)} · Fees {money(view.fees_paise)}"
    yield f"Total {money(view.total_paise)}"
    if view.eta_minutes is not None:
        yield f"Estimated delivery in {view.eta_minutes} minutes."
    if isinstance(view, Preview):
        yield f"Deliver to {view.delivery_address.address_line}, {view.delivery_address.city}."
        yield f"Review expires at {view.expires_at.isoformat()}."
    yield from view.model_dump()["warnings"]


def options(choices: list[Choice]) -> str:
    result = []
    for i, d in enumerate(choices, 1):
        eta = f"{d.eta_minutes} min" if d.eta_minutes is not None else "ETA unknown"
        result.append(
            f"{i}. {d.name} at {d.restaurant} · {money(d.price_paise)} · "
            f"spice {d.spice_level}/5 · {eta}"
        )
    return "\n".join(result)


def public_preview(preview: Preview) -> dict[str, Any]:
    return preview.model_dump(mode="json", exclude={"confirmation_id"})
