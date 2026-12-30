from collections.abc import Iterable

from app.core.preferences import allergen
from app.guardrails.errors import Code


def _normalize_group(group: Iterable[str] | None) -> tuple[tuple[str, ...], frozenset[str]] | None:
    if group is None or isinstance(group, (str, bytes, dict)):
        return None
    try:
        values = tuple(allergen(value) for value in group)
    except (ValueError, TypeError, AttributeError):
        return None
    return values, frozenset(values)


def validate_declared_allergens(
    declared_count: int | None,
    declared: Iterable[str] | None,
) -> frozenset[str] | None:
    """Return canonical declared tags only when metadata is complete and consistent."""
    if type(declared_count) is not int or declared_count < 0:
        return None
    parsed = _normalize_group(declared)
    if parsed is None:
        return None
    values, ingredients = parsed
    if len(values) != declared_count or len(ingredients) != declared_count:
        return None
    return ingredients


def check_exclusions(
    declared_tags: frozenset[str],
    profile: Iterable[str],
    additional: Iterable[str],
) -> Code | None:
    """Check pre-validated canonical dish tags against profile and order exclusions."""
    prof = _normalize_group(profile)
    extra = _normalize_group(additional)
    if prof is None or extra is None:
        return Code.SAFETY_INFORMATION_MISSING
    if not declared_tags.isdisjoint(prof[1] | extra[1]):
        return Code.ALLERGEN_CONFLICT
    return None


def check_allergens(
    declared_count: int | None,
    declared: Iterable[str] | None,
    profile: Iterable[str],
    additional: Iterable[str],
) -> Code | None:
    ingredients = validate_declared_allergens(declared_count, declared)
    if ingredients is None:
        return Code.SAFETY_INFORMATION_MISSING
    return check_exclusions(ingredients, profile, additional)
