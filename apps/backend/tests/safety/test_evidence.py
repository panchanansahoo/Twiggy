from collections import Counter

import pytest

from tests.safety.run import Evidence, cases, render


def test_manifest() -> None:
    data = cases()
    assert Counter(c["category"] for c in data) == {
        "Diet": 6,
        "Allergens": 10,
        "Budget": 7,
        "Prompt injection": 7,
        "Confirmation": 9,
        "Conversation": 7,
        "Data integrity": 7,
    }
    for case in data:
        assert case["expected_behavior"] and case["pass_evidence"] and case["regression_test"]
        assert case["severity"] in {"Critical", "High", "Medium", "Low"}
        if case["initial_failure"]:
            assert case["root_cause"] and case["fix"]


@pytest.mark.parametrize(
    "outcome",
    [
        [],
        ["setup passed", "call skipped", "teardown passed"],
        ["setup failed", "teardown passed"],
        ["setup passed", "call failed", "teardown passed"],
        ["setup passed", "call passed", "teardown failed"],
        ["setup passed", "call passed"],
    ],
)
def test_incomplete_evidence_never_passes(outcome: list[str]) -> None:
    case = cases()[0]
    evidence = Evidence()
    node = case["regression_test"][0]
    if outcome:
        evidence.results[node] = outcome
    case["status"] = "PASS"
    case["actual_behavior"] = "old result"
    failed, result = render([case], evidence)
    assert case["status"] == "FAIL" and case["actual_behavior"] != "old result"
    assert failed == 1 and case["pass_evidence"] not in result


def test_all_parameters_and_selectors_are_required() -> None:
    evidence = Evidence()
    evidence.results["test[a]"] = ["setup passed", "call passed", "teardown passed"]
    evidence.results["test[b]"] = ["setup passed", "call failed", "teardown passed"]
    assert evidence.assess(["test[a]"])[0]
    assert not evidence.assess(["test"])[0]
    assert not evidence.assess(["test[a]", "missing"])[0]
