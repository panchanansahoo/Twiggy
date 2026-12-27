"""Shared v1 dietary vocabulary and exact rupee conversion."""

import re
from decimal import Decimal

DIETS = ("veg", "jain", "eggetarian", "nonveg")
ALLERGENS = frozenset({"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"})
ALIASES = {"peanuts": "peanut", "tree_nuts": "tree_nut", "eggs": "egg", "soya": "soy"}


def code(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("invalid code")
    key = re.sub(r"[\s_-]+", "_", value.strip().casefold())
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key):
        raise ValueError("invalid code")
    return key


def allergen(value: str) -> str:
    if type(value) is str and value in ALLERGENS:
        return value
    key = code(value)
    key = ALIASES.get(key, key)
    if key not in ALLERGENS:
        raise ValueError("unsupported allergen")
    return key


def rupees(paise: int) -> int | Decimal:
    return paise // 100 if paise % 100 == 0 else Decimal(paise) / 100


def to_paise(rupees: Decimal | int) -> int:
    """Convert without a float intermediate, rounding or Decimal context truncation."""
    if type(rupees) not in (int, Decimal):
        raise TypeError("expected integral rupees or Decimal")
    amount = Decimal(rupees)
    if not amount.is_finite() or amount < 0 or amount > Decimal("92233720368547758.07"):
        raise ValueError("amount is outside the supported range")
    if amount != 0 and amount.adjusted() < -2:
        raise ValueError("fractional paise")
    numerator, denominator = amount.as_integer_ratio()
    paise, remainder = divmod(numerator * 100, denominator)
    if remainder:
        raise ValueError("fractional paise")
    return paise
