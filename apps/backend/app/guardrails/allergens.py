from collections.abc import Iterable

from app.core.preferences import allergen
from app.guardrails.errors import Code


def check_allergens(
    declared_count: int | None,
    declared: Iterable[str] | None,
    profile: Iterable[str],
    additional: Iterable[str],
) -> Code | None:
    if (
        declared is None
        or isinstance(declared, (str, bytes, dict))
        or type(declared_count) is not int
        or declared_count < 0
    ):
        return Code.SAFETY_INFORMATION_MISSING
    try:
        values = tuple(allergen(value) for value in declared)
        ingredients = set(values)
        exclusions = {allergen(value) for group in (profile, additional) for value in group}
    except (ValueError, TypeError, AttributeError):
        return Code.SAFETY_INFORMATION_MISSING
    if len(values) != declared_count or len(ingredients) != declared_count:
        return Code.SAFETY_INFORMATION_MISSING
    if not ingredients.isdisjoint(exclusions):
        return Code.ALLERGEN_CONFLICT
    return None
