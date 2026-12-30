from decimal import Decimal

import pytest

from app.guardrails.diet import accepts
from app.services.delivery import estimate_travel
from app.services.search_terms import matches


@pytest.mark.parametrize(
    ("diet", "permitted"),
    [
        ("veg", {"veg", "jain"}),
        ("jain", {"jain"}),
        ("eggetarian", {"veg", "jain", "egg"}),
        ("nonveg", {"veg", "jain", "egg", "nonveg"}),
        ("unknown", set()),
    ],
)
def test_diet_matrix(diet: str, permitted: set[str]) -> None:
    for kind in ["veg", "egg", "nonveg", "unknown"]:
        assert accepts(diet, kind, False) == (kind in permitted)
        assert accepts(diet, kind, True) == (kind == "veg" and "jain" in permitted)
    assert not accepts("veg", "veg", 1)  # type: ignore[arg-type]
    assert not accepts("nonveg", "veg", 0)  # type: ignore[arg-type]


def test_travel_distance_rounds_minutes_up() -> None:
    zero = Decimal(0)
    one = Decimal(1)
    north = estimate_travel(zero, zero, one, zero, 20)
    east = estimate_travel(zero, zero, zero, one, 20)
    assert north is not None and north == east
    assert north.distance_km == 111.195 and north.minutes == 334
    fast = estimate_travel(zero, zero, zero, one, 40)
    assert fast is not None and fast.minutes == 167
    tiny = estimate_travel(zero, zero, zero, Decimal("0.0000001"), 20)
    assert tiny is not None and tiny.minutes == 1
    routed = estimate_travel(zero, zero, one, zero, 20, road_factor=1.3, buffer_minutes=5)
    assert routed is not None
    assert routed.distance_km == 144.554
    assert routed.minutes == 439
    assert estimate_travel(zero, zero, None, None, 20) is None


@pytest.mark.parametrize(
    ("text", "label"),
    [
        (" BiRiYaNi ", "Veg Dum Biryani"),
        ("idly-sambhar", "Idli Sambar (Regular)"),
        ("southindian", "South Indian"),
        ("sea food", "Seafood"),
        ("indo-chinese", "Chinese"),
        ("PANIPURI", "Pani Puri"),
        ("Dosas", "Masala Dosa"),
        ("chili paneer", "Chilli Paneer"),
    ],
)
def test_search_aliases(text: str, label: str) -> None:
    assert matches(text, label)
    assert not matches("%_", label)
