"""Ask one question per unresolved decision."""

import re
from collections.abc import Sequence

from app.agent.planner import ordinal
from app.agent.state import Memory


class Ask(Exception):
    def __init__(self, question: str, action: str = "clarify"):
        super().__init__(question)
        self.question = question
        self.action = action


def check(m: Memory) -> None:
    problem = m.active_constraints.blocked
    questions = {
        "allergen": "Which allergen should I exclude from your order?",
        "diet": "Which dish fits the stricter diet you already selected?",
        "unsupported": "I can't verify that restriction from this menu. Would you like to stop?",
        "spice": "Which spice level from 0 to 5 would you like?",
        "budget": "What is your maximum total in whole rupees?",
    }
    if problem:
        raise Ask(questions[problem])


def choose(text: str, items: Sequence[tuple[str, str]], selected: str | None, action: str) -> str:
    explicit = re.search(r"\bd[0-9]{4}\b", text)
    if explicit and any(i == explicit[0].upper() for i, _ in items):
        return explicit[0].upper()
    index = ordinal(text)
    if index and index <= len(items):
        return items[index - 1][0]
    named = [i for i, name in items if name.casefold() in text]
    if explicit or len(named) > 1:
        raise Ask("Which single dish ID do you mean?", action)
    if len(named) == 1 and not index:
        return named[0]
    reference = re.search(r"\b(it|that|this|same|again|one|double)\b", text)
    if not explicit and index is None and reference and selected in {i for i, _ in items}:
        assert selected
        return selected
    if (
        len(items) == 1
        and not explicit
        and index is None
        and (
            reference
            or (action == "update" and re.search(r"quantity|change|set|update|^\d+$", text))
            or (action == "remove" and re.fullmatch(r"(?:remove|delete)(?: the item)?[!.]?", text))
        )
    ):
        return items[0][0]
    question = (
        "Which cart item do you mean?"
        if action in {"update", "replace", "remove"}
        else "Which dish would you like to add?"
    )
    raise Ask(question, action)
