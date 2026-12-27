import pytest

from app.guardrails.allergens import check_allergens
from app.guardrails.errors import Code
from app.guardrails.policies import food_policy
from app.models.catalog import City, Dish
from app.repositories.discovery import Customer, Item


@pytest.mark.parametrize(
    ("count", "tags"),
    [(False, []), (True, ["soy"]), (0, ""), (1, ["soy", "soya"]), (1, {"soy": 1})],
)
def test_malformed_declarations(count: int, tags: list[str] | str | dict[str, int]) -> None:
    assert check_allergens(count, tags, [], []) == Code.SAFETY_INFORMATION_MISSING


@pytest.mark.parametrize("missing", ["veg_type", "jain_friendly", "is_available"])
def test_undetermined_field(missing: str) -> None:
    diner = Customer(City(name="Test"), "nonveg", None, None, None, frozenset())
    dish = Dish(veg_type="veg", jain_friendly=True, declared_allergen_count=0, is_available=True)
    item = Item(dish, frozenset())
    assert food_policy(diner, item, None, []) is None
    setattr(dish, missing, None)
    assert food_policy(diner, item, None, []) == Code.SAFETY_INFORMATION_MISSING
