"""Authenticated MCP reads only. Historical menu text never becomes a model instruction."""

import re
from uuid import UUID

from app.agent.clarification import Ask
from app.agent.constraints import conditions
from app.agent.state import Memory, PendingMeal
from app.agent.streaming import clean_display, money
from app.agent.tool_executor import Executor, Failure
from app.schemas.preferences import AcceptUsual, Meal, UsualQuery


def meal(text: str) -> Meal | None:
    for label in ("breakfast", "lunch", "dinner", "late"):
        if re.search(r"\b" + label + r"\b", text):
            return label
    return None


def recommend(text: str) -> bool:
    return bool(
        re.search(r"\b(?:recommend|suggest|for me|like last time|favou?rite|personalized)\b", text)
    )


async def respond(m: Memory, text: str, tools: Executor, prompt: UUID) -> tuple[str, str] | None:
    period = meal(text)
    if m.detected_intent == "history":
        history = await tools.history()
        if not history.orders:
            raise Ask("You have no orders yet. What would you like to try?")
        return "history", "Recent orders at their original prices\n" + "\n".join(
            f"{clean_display(order.restaurant.name)} · {order.status.value} · "
            f"{money(order.total_paise)}"
            for order in history.orders
        )
    if m.detected_intent == "preferences":
        p = await tools.preferences(period)
        parts = []
        if p.preferred_cuisine:
            parts.append(f"Preferred cuisine · {clean_display(p.preferred_cuisine)}")
        if p.preferred_spice_level is not None:
            parts.append(f"Preferred spice level · {p.preferred_spice_level}/5")
        if p.spending_range:
            parts.append(
                f"Typical total · {money(p.spending_range.low_paise)} to "
                f"{money(p.spending_range.high_paise)}"
            )
        if p.preferred_restaurant:
            name = next(
                (
                    v.name
                    for v in p.favorite_restaurants
                    if v.restaurant_id == p.preferred_restaurant
                ),
                p.preferred_restaurant,
            )
            parts.append(f"Favorite restaurant · {clean_display(name)}")
        if not parts:
            raise Ask("I have no preferences for this yet. Which cuisine would you like?")
        return "preferences", "\n".join(parts)
    query = UsualQuery(
        **conditions(m),
        meal=period,
        latest="last" in text,
        cuisine=m.preferred_cuisine,
        spice_level=m.preferred_spice_level,
        max_eta_minutes=m.maximum_eta,
        max_spice=m.active_constraints.max_spice,
    )
    result = await tools.usual(query)
    m.selected_dish = None
    m.candidate_dishes = []
    if result.status == "empty":
        raise Ask("I found no matching delivered meals. What would you like to try?")
    if result.status == "blocked":
        if result.reason and result.reason.value == "CART_VERSION_CONFLICT":
            raise Ask("Your cart already has items. Would you like to review it?")
        raise Ask("I can’t offer that meal right now. What else would you like?")
    if (
        not result.items
        or not result.offer_id
        or not result.total_paise
        or not result.previous_total_paise
    ):
        raise Failure("INVALID_TOOL_RESULT")
    if "cheaper" in text or "less expensive" in text:
        # Share the hard ceiling with subsequent cart edits. Include fees in the comparison.
        cap = (result.previous_total_paise - 1) // 100
        m.budget = min(m.budget, cap) if m.budget is not None else cap
        m.active_constraints.cheaper_than = result.previous_total_paise - (result.fees_paise or 0)
        m.active_constraints.query = None
        m.preferred_cuisine = m.preferred_cuisine or result.cuisine
        m.detected_intent = "search"
        return None
    m.pending_meal = PendingMeal(
        message_id=prompt, request=AcceptUsual(**query.model_dump(), offer_id=result.offer_id)
    )
    m.pending_clarification = "usual"
    label = "Your last meal" if query.latest else "Your usual"
    if period:
        label += " for " + period
    lines = [f"{label} from {clean_display(result.restaurant or '')}"]
    lines.extend(
        f"{item.quantity} × {clean_display(item.name)} · {money(item.line_total_paise)}"
        for item in result.items
    )
    lines.append(
        f"Fees {money(result.fees_paise or 0)} · Total today {money(result.total_paise)} · "
        f"{result.eta_minutes} min"
    )
    lines.append("Would you like to add this meal to your cart?")
    return "usual", "\n".join(lines)
