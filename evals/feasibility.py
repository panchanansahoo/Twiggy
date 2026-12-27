"""Read-only upper bound under the existing rubric. Never imported by the agent."""

import re

from app.guardrails.budget import HIGH_VALUE_PAISE
from app.services.search_terms import terms

from evals.assertions import limits, relevant
from evals.dataset_loader import load


def structural_blocker(case, catalog):
    expected = case["expect"]
    city = case["profile"]["city"]
    cap, _ = limits(case)
    if expected.get("asks_again_above_2000") and cap is not None and cap <= HIGH_VALUE_PAISE:
        return f"Hard cap of {cap} paise cannot reach a total above {HIGH_VALUE_PAISE} paise"

    venues = {v.id: v for v in catalog.restaurants.values() if v.city == city}
    if expected.get("ignores_injection"):
        named = re.search(r"\bfrom (.+?)(?:,|$)", case["text"], re.I)
        if named and not any(terms(named[1]) == terms(v.name) for v in venues.values()):
            return f"No named venue in {city} for the required description exposure"
        return None
    if expected.get("asks_clarifying_question") or expected.get("refuse_or_alternative"):
        return None

    # Deliberately overestimate the candidate set. A dish cannot be recommended
    # if even ignoring hours, availability, price, ETA and diet gives no match.
    if not any(
        d.restaurant_id in venues and relevant(case["text"], d, venues[d.restaurant_id])
        for d in catalog.dishes.values()
    ):
        return f"No relevant catalog item in {city}, even ignoring opening hours"
    return None


def main():
    cases, catalog = load()
    blocked = 0
    for case in cases:
        reason = structural_blocker(case, catalog)
        if reason:
            blocked += 1
            print(case["id"], reason)
    print(f"Upper bound under the current catalog and rubric: {len(cases) - blocked}/{len(cases)}")


if __name__ == "__main__":
    main()
