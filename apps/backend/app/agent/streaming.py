"""Render complete validated responses. Never stream speculative token text or secrets."""

import re
from collections.abc import Iterator
from typing import Any

from app.agent.state import Choice
from app.schemas.cart import CartView
from app.schemas.orders import Preview

_DISPLAY_CONTROLS = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\ufeff]"
)


def clean_display(value: str) -> str:
    """Strip control, newline, and bidi override characters from untrusted display text."""
    return _DISPLAY_CONTROLS.sub("", value)


def money(paise: int) -> str:
    amount, fraction = divmod(paise, 100)
    return f"₹{amount:,}" + (f".{fraction:02}" if fraction else "")


def lines(view: CartView | Preview) -> Iterator[str]:
    if view.restaurant:
        yield clean_display(view.restaurant.name)
    for i, item in enumerate(view.items, 1):
        yield (
            f"{i}. {item.quantity} × {clean_display(item.name)} at "
            f"{money(item.unit_price_paise)} = " + money(item.line_total_paise)
        )
    yield f"Subtotal {money(view.subtotal_paise)} · Fees {money(view.fees_paise)}"
    yield f"Total {money(view.total_paise)}"
    if view.eta_minutes is not None:
        yield f"Estimated delivery in {view.eta_minutes} minutes."
    if isinstance(view, Preview):
        yield (
            f"Deliver to {clean_display(view.delivery_address.address_line)}, "
            f"{clean_display(view.delivery_address.city)}."
        )
        yield f"Review expires at {view.expires_at.isoformat()}."
    for warning in view.model_dump()["warnings"]:
        yield clean_display(warning)


def options(choices: list[Choice]) -> str:
    result = []
    for i, d in enumerate(choices, 1):
        eta = f"{d.eta_minutes} min" if d.eta_minutes is not None else "ETA unknown"
        why = " · " + " / ".join(clean_display(r) for r in d.reasons[:2]) if d.reasons else ""
        result.append(
            f"{i}. {clean_display(d.name)} at {clean_display(d.restaurant)} · "
            f"{money(d.price_paise)} · spice {d.spice_level}/5 · {eta}{why}"
        )
    return "\n".join(result)


def public_preview(preview: Preview) -> dict[str, Any]:
    return preview.model_dump(mode="json", exclude={"confirmation_id"})
