"""Deterministic eligibility of a single catalog record, independent of transport."""

from collections.abc import Iterable

from app.core.preferences import DIETS, to_paise
from app.guardrails.allergens import check_exclusions, validate_declared_allergens
from app.guardrails.diet import accepts, strictest
from app.guardrails.errors import Code, Denied
from app.models.commerce import Cart
from app.repositories.discovery import Customer, ItemLike


def food_policy(
    user: Customer, item: ItemLike, extra_diet: str | None, extra_allergens: Iterable[str]
) -> Code | None:
    dish = item.dish
    if dish.is_available is False:
        return Code.DISH_UNAVAILABLE
    if (
        dish.is_available is not True
        or dish.veg_type not in ("veg", "egg", "nonveg")
        or user.diet not in DIETS
        or (extra_diet is not None and extra_diet not in DIETS)
        or type(dish.jain_friendly) is not bool
        or (dish.jain_friendly and dish.veg_type != "veg")
    ):
        return Code.SAFETY_INFORMATION_MISSING
    if not accepts(user.diet, dish.veg_type, dish.jain_friendly) or (
        extra_diet is not None and not accepts(extra_diet, dish.veg_type, dish.jain_friendly)
    ):
        return Code.DIET_VIOLATION
    declared_tags = validate_declared_allergens(dish.declared_allergen_count, item.allergens)
    if declared_tags is None:
        return Code.SAFETY_INFORMATION_MISSING
    conflict = check_exclusions(declared_tags, user.allergens, extra_allergens)
    if conflict:
        return conflict
    # Conflicting classification and ingredient metadata cannot establish safety.
    if (
        (dish.veg_type == "egg" and "egg" not in declared_tags)
        or (dish.veg_type == "veg" and "egg" in declared_tags)
        or (dish.veg_type != "nonveg" and "shellfish" in declared_tags)
    ):
        return Code.SAFETY_INFORMATION_MISSING
    return None


def tighten(cart: Cart, budget: int | None, allergens: list[str], diet: str | None) -> bool:
    new_limit = cart.spend_limit_paise
    if budget is not None:
        requested = to_paise(budget)
        if new_limit is not None and requested > new_limit:
            raise Denied(Code.BUDGET_EXCEEDED, order_budget_paise=new_limit)
        new_limit = requested
    new_diet = strictest(cart.extra_diet, diet) if diet else cart.extra_diet
    tags = sorted(set(cart.extra_allergens).union(allergens))
    if (new_limit, new_diet, tags) == (
        cart.spend_limit_paise,
        cart.extra_diet,
        cart.extra_allergens,
    ):
        return False
    cart.spend_limit_paise, cart.extra_diet, cart.extra_allergens = new_limit, new_diet, tags
    return True
