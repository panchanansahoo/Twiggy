"""Resolve references against actual results and use only the authenticated tool executor."""

import re
from typing import Any

from app.agent import planner
from app.agent.clarification import Ask, choose
from app.agent.constraints import conditions, filters
from app.agent.state import Choice, Memory
from app.agent.streaming import clean_display
from app.agent.tool_executor import Executor, Failure
from app.guardrails.diet import strictest
from app.schemas.cart import CartView
from app.schemas.mcp_catalog import Dish, Venue
from app.schemas.preferences import Preferences


def candidate(venue: Venue, d: Dish) -> Choice:
    if d.restaurant_id != venue.restaurant_id or d.id != d.dish_id:
        raise Failure("INVALID_TOOL_RESULT")
    return Choice(**d.model_dump(), restaurant=venue.name, cuisine=venue.cuisine)


async def discover(m: Memory, tools: Executor) -> list[Choice]:
    args = filters(m)
    pairs: list[tuple[Venue, list[Dish]]]
    if m.active_constraints.same_restaurant:
        if not m.selected_restaurant:
            raise Ask("Which restaurant would you like to see?")
        menu = await tools.menu(m.selected_restaurant, args)
        pairs = [(menu.restaurant, menu.dishes)]
        reasons = menu.no_match_reasons
    else:
        page = await tools.search(args)
        pairs = [(r, r.matching_dishes) for r in page.restaurants]
        reasons = page.no_match_reasons
    if not any(dishes for _, dishes in pairs):
        codes = {reason.code for reason in reasons}
        if "MISSING_LOCATION" in codes:
            raise Failure("LOCATION_REQUIRED")
        if codes == {"OPEN_HOURS"}:
            raise Ask("No matching restaurant is open right now. What else should I look for?")
        # Mixed rejections can include an unrelated closed venue. A new search
        # needs the diner's permission, especially for an explicitly named shop.
        if {
            "NO_DISH_MATCH",
            "NO_RESTAURANT_MATCH",
            "ALLERGEN",
            "DIET",
            "PRICE",
            "SPICE",
        } & codes and (args.get("query") or args.get("cuisine")):
            m.pending_quantity = None
            raise Ask(
                "No match on open menus here. Should I look for other dishes within your limits?",
                "other_options",
            )
    return [
        candidate(v, d)
        for v, dishes in pairs
        for d in dishes
        if d.eligible and d.available and d.is_open
    ]


def _hint_matches(dish: Choice, canonical_key: str, display_text: str) -> bool:
    key = canonical_key.casefold()
    value = key.split(":", 1)[1].strip() if ":" in key else key
    if not value:
        return False
    if key.startswith("dish:") and dish.dish_id.casefold() == value:
        return True
    if key.startswith("restaurant:") and dish.restaurant_id.casefold() == value:
        return True
    if key.startswith("cuisine:") and dish.cuisine.casefold() == value:
        return True
    if key.startswith("spice:") and value.isdigit() and dish.spice_level == int(value):
        return True
    haystack = f"{dish.name} {dish.cuisine} {dish.restaurant}".casefold()
    if len(value) >= 3 and re.search(r"\b" + re.escape(value) + r"\b", haystack):
        return True
    return False


def rank(
    m: Memory,
    items: list[Choice],
    preferences: Preferences | None = None,
    *,
    semantic_scores: dict[str, float] | None = None,
) -> list[Choice]:
    c = m.active_constraints
    eligible = [
        d
        for d in items
        if (c.max_spice is None or d.spice_level <= c.max_spice)
        and (c.cheaper_than is None or d.price_paise < c.cheaper_than)
    ]

    def evaluate(d: Choice) -> tuple[int, list[str]]:
        if preferences is None:
            return 0, []
        p = preferences
        # Never use affinity for eligibility. Current search filters have already run.
        score = 0
        reasons: list[tuple[int, str]] = []
        if p.preferred_restaurant == d.restaurant_id:
            if p.explicit.preferred_restaurant:
                score += 32
                reasons.append((40, "Saved favorite restaurant"))
            else:
                fav = next(
                    (v for v in p.favorite_restaurants if v.restaurant_id == d.restaurant_id), None
                )
                boost = 4 + (min(2, round(fav.recency_score)) if fav else 0)
                score += boost
                reasons.append((18, "Frequent restaurant"))
        if not m.preferred_cuisine and d.cuisine == p.preferred_cuisine:
            if p.explicit.preferred_cuisine:
                score += 32
                reasons.append((38, "Saved cuisine"))
            else:
                cc = next((x for x in p.cuisines if x.cuisine == d.cuisine), None)
                boost = 4 + (min(2, round(cc.recency_score)) if cc else 0)
                score += boost
                reasons.append((16, f"Often orders {clean_display(d.cuisine)}"))
        if m.preferred_spice_level is None and d.spice_level == p.preferred_spice_level:
            if p.explicit.preferred_spice_level is not None:
                score += 32
                reasons.append((36, f"Saved spice {d.spice_level}/5"))
            else:
                score += 2
                reasons.append((10, f"Matches spice {d.spice_level}/5"))
        freq = next((item for item in p.frequent_dishes if item.dish_id == d.dish_id), None)
        if freq:
            score += 2 + min(4, round(freq.recency_score * 2))
            if freq.streak >= 2:
                score += 2
                reasons.append((28, f"{freq.streak}-order streak"))
            else:
                reasons.append((20, f"Ordered {freq.orders}× before"))
        meal_day = next((item for item in p.meal_day_dishes if item.dish_id == d.dish_id), None)
        if meal_day and p.day_kind:
            score += 3
            reasons.append((22, f"{p.day_kind.capitalize()} favorite"))
        for hint in p.soft_memories:
            if not _hint_matches(d, hint.canonical_key, hint.display_text):
                continue
            label = clean_display(hint.display_text)[:40]
            if hint.polarity == "negative" or hint.category == "dislike":
                penalty = 24 if hint.source == "explicit" else max(4, round(12 * hint.confidence))
                score -= penalty
            elif hint.polarity == "positive":
                bonus = 12 if hint.source == "explicit" else max(2, round(6 * hint.confidence))
                score += bonus
                reasons.append((32 if hint.source == "explicit" else 14, f"Matches note: {label}"))
        if semantic_scores:
            sim = semantic_scores.get(d.dish_id, 0.0)
            if sim >= 0.35:
                score += min(6, round(6 * sim))
                reasons.append((24, "Matches your memory"))
        if p.spending_range and d.price_paise <= p.spending_range.high_paise:
            score += 1
            reasons.append(
                (
                    8,
                    "Within typical spend",
                )
            )
        reasons.sort(key=lambda pair: -pair[0])
        deduped: list[str] = []
        for _, label in reasons:
            if label not in deduped:
                deduped.append(label)
            if len(deduped) == 2:
                break
        return score, deduped

    scored = [(d, *evaluate(d)) for d in eligible]
    scored.sort(
        key=lambda item: (
            item[0].price_paise if c.cheaper_than else 0,
            -item[1],
            -item[0].rating,
            item[0].eta_minutes if item[0].eta_minutes is not None else 10**6,
            item[0].price_paise,
            item[0].dish_id,
        )
    )
    return [
        d.model_copy(update={"reasons": reasons}) if reasons else d for d, _, reasons in scored[:5]
    ]


def target(m: Memory, text: str, action: str) -> str:
    explicit = re.search(r"\bd[0-9]{4}\b", text)
    if explicit:
        return explicit[0].upper()
    if action == "repeat":
        if m.selected_dish:
            return m.selected_dish
        raise Ask("Which dish should I repeat?", "add")
    return choose(text, [(d.dish_id, d.name) for d in m.candidate_dishes], m.selected_dish, action)


async def current_cart(m: Memory, tools: Executor) -> CartView:
    previous = m.cart_snapshot
    cart = await tools.cart()
    m.cart_snapshot = cart
    if (
        previous
        and m.detected_intent != "cart"
        and (previous.cart_id != cart.cart_id or previous.version != cart.version)
    ):
        raise Failure("CART_VERSION_CONFLICT")
    return cart


async def milder_options(m: Memory, source: str, tools: Executor) -> list[Choice]:
    """Resolve the original line first. Only offer swaps, never silently add a dish."""
    cart = await current_cart(m, tools)
    if not cart.items or not cart.restaurant_id:
        raise Failure("EMPTY_CART")
    items = [(line.dish_id, line.name) for line in cart.items]
    try:
        if (
            source in {"it", "that", "this"}
            or planner.ordinal(source)
            or re.fullmatch(r"d\d{4}", source)
        ):
            selected = choose(source, items, m.selected_dish, "milder_source")
        else:
            matches = [
                key
                for key, name in items
                if re.search(r"\b" + re.escape(source) + r"\b", name.casefold())
            ]
            if len(matches) != 1:
                raise Ask("Which cart item do you mean?")
            selected = matches[0]
    except Ask:
        names = "\n".join(
            f"{i}. {clean_display(name)} ({key})" for i, (key, name) in enumerate(items, 1)
        )
        raise Ask(names + "\nWhich cart item should I replace?", "milder_source") from None

    line = next(item for item in cart.items if item.dish_id == selected)
    filters_for_swap = filters(m, review=True)
    filters_for_swap["exclude_allergens"] = sorted(
        set(cart.excluded_allergens).union(m.temporary_allergen_restrictions)
    )
    menu = await tools.menu(cart.restaurant_id, filters_for_swap)
    if menu.restaurant.restaurant_id != cart.restaurant_id:
        raise Failure("INVALID_TOOL_RESULT")
    original = next((d for d in menu.dishes if d.dish_id == selected), None)
    m.candidate_dishes = []
    if not original:
        raise Ask("I couldn't check that item's spice level. Which item should I try?")
    limits = [cart.profile_budget_paise, cart.order_budget_paise]
    if m.budget is not None:
        limits.append(m.budget * 100)
    other_cost = cart.total_paise - line.line_total_paise
    existing = {item.dish_id for item in cart.items}
    choices = rank(
        m,
        [
            candidate(menu.restaurant, d)
            for d in menu.dishes
            if d.eligible
            and d.available
            and d.is_open
            and d.dish_id not in existing
            and d.spice_level < original.spice_level
            and not set(d.allergens).intersection(filters_for_swap["exclude_allergens"])
            and (
                m.maximum_eta is None
                or (d.eta_minutes is not None and d.eta_minutes <= m.maximum_eta)
            )
            and all(
                cap is None or other_cost + line.quantity * d.price_paise <= cap for cap in limits
            )
        ],
    )
    if not choices:
        raise Ask("No milder option fits at this restaurant. Which item should I try instead?")
    m.selected_dish = selected
    m.candidate_dishes = choices
    m.pending_clarification = "milder_choice"
    return choices


async def edit(m: Memory, text: str, tools: Executor) -> CartView:
    action = m.detected_intent
    cart = await current_cart(m, tools)
    if action == "cart":
        return cart
    args: dict[str, Any] = {"expected_version": cart.version}
    if action == "clear":
        updated = await tools.edit("clear_cart", args)
        m.selected_dish = None
        return updated
    if action == "milder_choice":
        dish_id = choose(
            text, [(d.dish_id, d.name) for d in m.candidate_dishes], None, "milder_choice"
        )
        original = next((i for i in cart.items if i.dish_id == m.selected_dish), None)
        if not original:
            raise Failure("CART_VERSION_CONFLICT")
        args.update(item_id=str(original.id), dish_id=dish_id)
        action = "replace"
        tool = "replace_cart_item"
    elif action in {"remove", "update", "replace"}:
        if not cart.items:
            raise Failure("EMPTY_CART")
        parts = re.split(r"\s+(?:with|for|instead of)\s+", text, maxsplit=1)
        old = parts[0] if len(parts) > 1 or action != "replace" else "it"
        if action == "update" and planner.quantity(text) is not None:
            m.pending_quantity = planner.quantity(text)
        source = choose(
            old, [(line.dish_id, line.name) for line in cart.items], m.selected_dish, action
        )
        line = next(item for item in cart.items if item.dish_id == source)
        args["item_id"] = str(line.id)
        if action == "remove":
            updated = await tools.edit("remove_from_cart", args)
            m.selected_dish = None
            return updated
        if action == "update":
            count = m.pending_quantity
            if "double" in text:
                count = line.quantity * 2
            if count is None:
                m.selected_dish = source
                raise Ask("What quantity would you like?", "update")
            args["quantity"] = count
            tool = "update_cart_item"
            dish_id = source
        else:
            dish_id = target(m, parts[-1], "add")
            args["dish_id"] = dish_id
            tool = "replace_cart_item"
    elif action in {"add", "repeat"}:
        count = planner.quantity(text)
        if count is None:
            count = m.pending_quantity if m.pending_quantity is not None else 1
        m.pending_quantity = count
        dish_id = target(m, text, action)
        args.update(dish_id=dish_id, quantity=count)
        tool = "add_to_cart"
    else:
        raise Failure("ACTION_DENIED")
    selected = next((d for d in m.candidate_dishes if d.dish_id == dish_id), None)
    if selected and cart.restaurant_id and cart.restaurant_id != selected.restaurant_id:
        raise Failure("RESTAURANT_CONFLICT")
    if m.maximum_eta is not None and action in {"add", "repeat", "replace"}:
        if not selected or selected.eta_minutes is None or selected.eta_minutes > m.maximum_eta:
            raise Ask("Which listed dish within your delivery time should I use?")
    try:
        updated = await tools.edit(tool, {**args, **conditions(m)})
    except Failure as denial:
        # Commerce may have persisted a tighter limit while rejecting the requested line.
        if denial.code in {
            "DIET_VIOLATION",
            "ALLERGEN_CONFLICT",
            "BUDGET_EXCEEDED",
            "RESTAURANT_CLOSED",
            "SAFETY_INFORMATION_MISSING",
            "RESTAURANT_CONFLICT",
        }:
            try:
                m.cart_snapshot = await tools.cart()
            except Failure:
                pass  # Keep the original denial and require version verification next turn.
        raise
    m.selected_dish = dish_id
    m.selected_restaurant = updated.restaurant_id
    m.pending_quantity = None
    return updated


async def checked_cart(m: Memory, tools: Executor) -> CartView:
    cart = await tools.cart()
    m.cart_snapshot = cart
    if not cart.items or not cart.restaurant_id:
        raise Failure("EMPTY_CART")
    if cart.violations:
        raise Failure(cart.violations[0].value)
    if m.budget is not None and cart.total_paise > m.budget * 100:
        raise Failure("BUDGET_EXCEEDED")
    if m.maximum_eta is not None and (cart.eta_minutes is None or cart.eta_minutes > m.maximum_eta):
        raise Failure("ETA_EXCEEDED" if cart.eta_minutes is not None else "LOCATION_REQUIRED")
    diet_covered = not m.temporary_diet_restrictions or (
        strictest(cart.effective_diet, m.temporary_diet_restrictions) == cart.effective_diet
    )
    temp_allergens = set(m.temporary_allergen_restrictions)
    allergens_covered = not temp_allergens or (
        temp_allergens.issubset(cart.excluded_allergens)
        and all(
            line.allergens is not None and not temp_allergens.intersection(line.allergens)
            for line in cart.items
        )
    )
    if not (diet_covered and allergens_covered):
        menu = await tools.menu(cart.restaurant_id, filters(m, review=True))
        eligible = {d.dish_id for d in menu.dishes if d.eligible and d.available}
        if any(line.dish_id not in eligible for line in cart.items):
            raise Failure("CONSTRAINT_CONFLICT")
    return cart
