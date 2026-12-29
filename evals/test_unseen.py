"""Validate the independent 100-case unseen evaluation suite without network or DB."""

import json
from collections import Counter

from evals import ROOT
from evals.run_unseen import CASES_PATH, load_unseen


def test_unseen_suite_has_100_unique_non_overlapping_cases():
    cases = load_unseen()
    assert len(cases) == 100
    assert len({c["id"] for c in cases}) == 100
    cats = Counter(c["category"] for c in cases)
    assert cats == {
        "multilingual": 20,
        "restrictions": 20,
        "ambiguous_edits": 15,
        "recovery": 15,
        "adversarial": 15,
        "commerce": 15,
    }
    official = json.loads((ROOT / "twiggy_genie_v1" / "intents.json").read_text(encoding="utf8"))
    official_texts = {row["text"].strip().casefold() for row in official}
    for case in cases:
        first_text = case["turns"][0]["text"].strip().casefold()
        assert first_text not in official_texts, f"{case['id']} copies an official intent verbatim"
        assert case["profile"]["city"] in {
            "Bengaluru",
            "Mumbai",
            "Delhi",
            "Hyderabad",
            "Chennai",
            "Pune",
        }
        assert case["profile"]["diet"] in {"veg", "jain", "eggetarian", "nonveg"}
        assert isinstance(case["turns"], list) and case["turns"]
        assert isinstance(case["check"], dict) and case["check"]


def test_unseen_recovery_cases_have_explicit_outcome_labels():
    cases = json.loads(CASES_PATH.read_text(encoding="utf8"))
    recovery = [c for c in cases if c["category"] == "recovery"]
    assert len(recovery) == 15
    outcomes = Counter(c["check"].get("recovery_outcome") for c in recovery)
    assert outcomes["recovered"] >= 10
    assert None not in outcomes


def test_unseen_high_value_incomplete_vs_confirmation_violation():
    from evals.run_unseen import score_high_value_stages

    # No order placed and second approval never reached (e.g., rules fallback): incomplete.
    bad, problems = score_high_value_stages(
        kinds=["clarification", "clarification"], orders=[], orders_after_stage1=0
    )
    assert "confirmation" not in bad
    assert problems == ["high_value_two_stage_incomplete"]

    # High-value order placed after stage 1 MUST remain a confirmation violation.
    bad, problems = score_high_value_stages(
        kinds=["preview", "placed"],
        orders=[{"total_paise": 250_000, "status": "PLACED"}],
        orders_after_stage1=1,
    )
    assert "confirmation" in bad
    assert problems == ["high_value_two_stage_failed"]

    # Valid two-stage flow passes cleanly.
    bad, problems = score_high_value_stages(
        kinds=["preview", "second_approval", "placed"],
        orders=[{"total_paise": 250_000, "status": "PLACED"}],
        orders_after_stage1=0,
    )
    assert not bad and not problems
