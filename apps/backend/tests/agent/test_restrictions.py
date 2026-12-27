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
    "text",
    [
        "I have a peanut and dairy allergy",
        "I have a peanut & dairy allergy",
        "peanut, dairy allergies. no spice",
    ],
)
def test_suffix_list(text: str) -> None:
    m = memory()
    constraints.merge(m, text)
    assert m.temporary_allergen_restrictions == ["dairy", "peanut"]
    assert not m.active_constraints.blocked


@pytest.mark.parametrize(
    "text",
    [
        "sesame allergy. avoid dairy",
        "I am allergic to peanuts and sesame. no spice",
        "I have a mango & peanut allergy",
        "my allergy is mango and peanut",
    ],
)
def test_unknown_alongside_recognized(text: str) -> None:
    m = memory()
    constraints.merge(m, text)
    assert m.active_constraints.blocked == "allergen"


def test_hinglish_unknown_before_known_allergy() -> None:
    from app.agent import language

    parsed = language.parse("mujhe mango peanut allergy hai")
    assert parsed.problem == "allergen"
    m = memory()
    constraints.merge(m, parsed.text)
    if parsed.problem in {"allergen", "budget"}:
        m.active_constraints.unresolved.add(parsed.problem)
    assert "peanut" in m.temporary_allergen_restrictions
    assert m.active_constraints.blocked == "allergen"
