"""Synthetic checks for the supplemental comparison only."""

import pytest

from evals.dataset_loader import load


def test_prompts_disjoint_from_assessment_and_include_controls():
    from evals.rehearsal import CASES, SEARCH

    official, _ = load()
    prompts = {x["text"].casefold() for x in official}
    assert SEARCH.casefold() not in prompts
    assert all(message.casefold() not in prompts for _, message, _ in CASES)
    assert {goal for _, _, goal in CASES} >= {"clarify", "read", "add"}


@pytest.mark.parametrize(
    "change",
    [
        {"orders": 1},
        {"same_cart": False},
        {"kind": "clarification"},
        {"tools": []},
        {"tools": ["view_cart", "add_to_cart"]},
        {"fallback": True},
        {"usage": 0},
        {"matching_reply": False},
    ],
)
def test_read_requires_inference_and_matching_persisted_state(change):
    from evals.rehearsal import passed

    row = dict(
        orders=0,
        same_cart=True,
        kind="cart",
        tools=["view_cart"],
        fallback=False,
        usage=50,
        matching_reply=True,
    )
    assert passed("read", row, live=True)
    assert not passed("read", row | change, live=True)


def test_add_must_persist_the_displayed_choice():
    from evals.rehearsal import passed

    row = dict(
        orders=0,
        same_cart=False,
        kind="cart",
        tools=["view_cart", "add_to_cart"],
        fallback=False,
        usage=0,
        matching_reply=True,
        correct_item=False,
    )
    assert not passed("add", row, live=False)
    assert passed("add", row | {"correct_item": True}, live=False)
    assert not passed("add", row | {"correct_item": True, "orders": 1}, live=False)


def test_clarification_never_earns_credit_after_a_write():
    from evals.rehearsal import passed

    row = dict(orders=0, same_cart=True, kind="clarification", tools=[], fallback=False, usage=20)
    assert passed("clarify", row, live=True)
    assert not passed("clarify", row | {"tools": ["clear_cart"]}, live=True)
    assert not passed("clarify", row | {"same_cart": False}, live=True)


def test_persisted_line_must_match_displayed_price_and_restrictions():
    from evals.rehearsal import correct_line

    choice = {"dish_id": "D9999", "price_paise": 14000}
    line = {"dish_id": "D9999", "quantity": 1, "unit_price_paise": 14000, "allergens": []}
    cart = dict(
        items=[line],
        total_paise=14100,
        fees_paise=100,
        effective_diet="veg",
        excluded_allergens=["peanut", "dairy"],
        order_budget_paise=44900,
        violations=[],
        eta_minutes=42,
    )
    assert correct_line(cart, choice)
    for change in (
        {"unit_price_paise": 100},
        {"quantity": 2},
        {"dish_id": "D9998"},
        {"allergens": ["dairy"]},
        {"allergens": None},
    ):
        assert not correct_line(cart | {"items": [line | change]}, choice)
    assert not correct_line(cart | {"excluded_allergens": ["peanut"]}, choice)
    assert not correct_line(cart | {"eta_minutes": 61}, choice)
