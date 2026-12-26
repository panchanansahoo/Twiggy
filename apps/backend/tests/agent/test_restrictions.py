import pytest

from app.agent import constraints
from tests.agent.test_safety import memory


@pytest.mark.parametrize(
    "text",
    [
        "No meat and peanuts",
        "No spice or peanuts",
        "No more than ₹400 and no peanuts",
        "I have a peanut allergy. Avoid dairy.",
        "I have a peanut allergy and avoid gluten",
    ],
)
def test_mixed_allergen_phrases(text: str) -> None:
    m = memory()
    constraints.merge(m, text)
    assert "peanut" in m.temporary_allergen_restrictions
    assert not m.active_constraints.blocked


@pytest.mark.parametrize(
    "text", ["no sesame and peanuts", "without meat or sesame", "allergic to sesame"]
)
def test_unknown_exclusion_stays_blocking(text: str) -> None:
    m = memory()
    constraints.merge(m, text)
    assert m.active_constraints.blocked == "allergen"
    constraints.merge(m, "add D0001 without dairy")
    assert m.active_constraints.blocked == "allergen"


@pytest.mark.parametrize(
    "text", ["I have a peanut and dairy allergy", "peanut, dairy allergies. no spice"]
)
def test_suffix_list(text: str) -> None:
    m = memory()
    constraints.merge(m, text)
    assert m.temporary_allergen_restrictions == ["dairy", "peanut"]
    assert not m.active_constraints.blocked


@pytest.mark.parametrize(
    "text", ["sesame allergy. avoid dairy", "I am allergic to peanuts and sesame. no spice"]
)
def test_unknown_alongside_recognized(text: str) -> None:
    m = memory()
    constraints.merge(m, text)
    assert m.active_constraints.blocked == "allergen"
