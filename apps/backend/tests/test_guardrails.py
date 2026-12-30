from uuid import uuid4

import pytest

from app.guardrails.allergens import check_allergens
from app.guardrails.budget import MAX_PAISE, amounts, check_budget, quantity
from app.guardrails.diet import strictest
from app.guardrails.errors import Code, Denied
from app.guardrails.ownership import require_owner
from app.models.commerce import Cart


@pytest.mark.parametrize(
    ("canonical", "alias"),
    [
        ("peanut", " Peanuts "),
        ("tree_nut", " Tree Nuts "),
        ("egg", " Eggs "),
        ("dairy", "DAIRY"),
        ("soy", " soYa "),
        ("gluten", "gLuTen"),
        ("shellfish", " shellfish "),
    ],
)
def test_aliases_in_both_restriction_sources(canonical: str, alias: str) -> None:
    for profile, extra in [([alias], []), ([], [alias])]:
        assert check_allergens(1, [canonical], profile, extra) == Code.ALLERGEN_CONFLICT
        assert check_allergens(0, [], profile, extra) is None
    assert check_allergens(1, [alias], [canonical], []) == Code.ALLERGEN_CONFLICT


@pytest.mark.parametrize(
    ("count", "tags"),
    [
        (None, []),
        (0, None),
        (1, []),
        (2, ["soy"]),
        (1, ["unknown"]),
        (0, ["egg"]),
        (2, ["soy", "soya"]),
    ],
)
def test_unknown_metadata(count: int | None, tags: list[str] | None) -> None:
    assert check_allergens(count, tags, [], []) == Code.SAFETY_INFORMATION_MISSING


@pytest.mark.parametrize(
    ("profile", "order", "total", "eval_user", "approved", "expected"),
    [
        (None, None, 100, False, False, None),
        (0, None, 100, False, False, Code.DEFAULT_BUDGET_APPROVAL_REQUIRED),
        (0, None, 100, False, True, None),
        (0, None, 100, True, True, Code.BUDGET_EXCEEDED),
        (500, 300, 300, False, False, None),
        (500, 300, 301, False, True, Code.BUDGET_EXCEEDED),
        (None, 0, 1, False, True, Code.BUDGET_EXCEEDED),
        (300, 500, 301, False, False, Code.DEFAULT_BUDGET_APPROVAL_REQUIRED),
        (300, 500, 501, False, True, Code.BUDGET_EXCEEDED),
    ],
)
def test_budget_precedence(
    profile: int | None,
    order: int | None,
    total: int,
    eval_user: bool,
    approved: bool,
    expected: Code | None,
) -> None:
    assert check_budget(total, profile, order, evaluation=eval_user, approved=approved) == expected


@pytest.mark.parametrize(("fee", "required"), [(0, 1), (1, 2)])
def test_approval_threshold(fee: int, required: int) -> None:
    result = amounts([(40000, 5)], fee)
    assert result.total == 200000 + fee and result.approvals == required
    assert amounts([], fee).total == 0
    with pytest.raises(Denied, match="BUDGET_EXCEEDED"):
        amounts([(MAX_PAISE, 2)], fee)


@pytest.mark.parametrize("value", [False, True, 0, -10, 2**31])
def test_quantity(value: int) -> None:
    with pytest.raises(Denied, match="INVALID_QUANTITY"):
        quantity(value)


@pytest.mark.parametrize("status", ["active", "abandoned", "ordered"])
def test_owner_and_status(status: str) -> None:
    owner = uuid4()
    cart = Cart(user_id=owner, status=status, version=7)
    with pytest.raises(Denied, match="NOT_FOUND"):
        require_owner(uuid4(), cart, 7)
    if status == "active":
        require_owner(owner, cart, 7)
        with pytest.raises(Denied, match="CART_VERSION_CONFLICT"):
            require_owner(owner, cart, 6)
    else:
        with pytest.raises(Denied, match="NOT_FOUND"):
            require_owner(owner, cart, 7)


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_tightening_is_monotonic(diet: str) -> None:
    assert strictest(diet, "nonveg") == diet
    assert strictest("jain", diet) == "jain"
    with pytest.raises(Denied, match="SAFETY_INFORMATION_MISSING"):
        strictest(diet, "unknown")


@pytest.mark.parametrize(
    "kind,tags,count",
    [
        ("veg", ["egg"], 1),
        ("egg", [], 0),
        ("veg", ["shellfish"], 1),
        ("unknown", [], 0),
        ("nonveg", [], None),
        ("nonveg", ["egg"], 2),
    ],
)
def test_incomplete_classification(kind: str, tags: list[str], count: int | None) -> None:
    from app.guardrails.policies import food_policy
    from app.models.catalog import City, Dish
    from app.repositories.discovery import Customer, Item

    diner = Customer(City(name="Test"), "nonveg", None, None, None, frozenset())
    item = Item(
        Dish(is_available=True, veg_type=kind, jain_friendly=False, declared_allergen_count=count),
        frozenset(tags),
    )
    assert food_policy(diner, item, None, []) == Code.SAFETY_INFORMATION_MISSING


def test_allergens_rejects_bad_exclusion_containers_and_bool_counts() -> None:
    assert check_allergens(True, ["egg"], [], []) == Code.SAFETY_INFORMATION_MISSING
    assert check_allergens(1, "egg", [], []) == Code.SAFETY_INFORMATION_MISSING
    assert check_allergens(1, ["peanut"], "peanut", []) == Code.SAFETY_INFORMATION_MISSING
    assert check_allergens(1, ["peanut"], {"egg": True}, []) == Code.SAFETY_INFORMATION_MISSING
    assert check_allergens(1, ["peanut"], [], {"peanut": True}) == Code.SAFETY_INFORMATION_MISSING
    assert check_allergens(1, ["peanut"], [], None) == Code.SAFETY_INFORMATION_MISSING  # type: ignore[arg-type]


def test_food_policy_handles_single_pass_allergen_iterator() -> None:
    from app.guardrails.policies import food_policy
    from app.models.catalog import City, Dish
    from app.repositories.discovery import Customer, Item

    diner = Customer(City(name="Test"), "veg", None, None, None, frozenset())
    # Generator would be exhausted on a second iteration inside food_policy().
    one_shot = (tag for tag in ["egg"])
    item = Item(
        Dish(is_available=True, veg_type="veg", jain_friendly=False, declared_allergen_count=1),
        one_shot,  # type: ignore[arg-type]
    )
    assert food_policy(diner, item, None, []) == Code.SAFETY_INFORMATION_MISSING
