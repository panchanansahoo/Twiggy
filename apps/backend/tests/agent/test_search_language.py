import pytest

from app.agent import constraints, planner
from app.agent.provider import Proposal
from tests.agent.test_safety import memory


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("get me a light vegetarian breakfast", None),
        ("vegetarian food, dairy free", None),
        ("show vegetarian dosa options at R001", "dosa"),
        ("order 3 dosas for the team", "dosas"),
        ("veg noodles for three", "noodles"),
        ("fried rice please", "fried rice"),
        ("chinese food, I am allergic to dairy", "chinese"),
        (
            "order something spicy under 250 that arrives in 40 minutes, no soy, I am vegetarian",
            None,
        ),
        ("order from Garden Square 12, whatever they recommend", "garden square 12"),
    ],
)
@pytest.mark.parametrize("model", [False, True])
def test_search_language(message: str, expected: str | None, model: bool) -> None:
    state = memory()
    proposal = Proposal(intent="search", query=message) if model else None
    constraints.merge(state, message)
    assert state.active_constraints.blocked is None
    assert planner.intent(state, message, proposal) == "search"
    planner.search_terms(state, message, proposal)
    assert state.active_constraints.query == expected
    if "no soy" in message:
        assert state.temporary_allergen_restrictions == ["soy"]
        assert state.maximum_eta == 40 and state.budget == 249


@pytest.mark.parametrize("label", ["vegetarian", "jain", "nonveg", "eggetarian"])
def test_diet_is_not_a_cuisine(label: str) -> None:
    state = memory()
    planner.search_terms(state, f"show {label} food", Proposal(intent="search", cuisine=label))
    assert state.preferred_cuisine is None
