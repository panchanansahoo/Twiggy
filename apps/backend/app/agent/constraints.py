"""Conservative conversational constraints, submitted to Commerce on every edit."""

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.agent.state import Memory
from app.core.preferences import allergen
from app.guardrails.diet import strictest

DIET = {
    "nonveg": r"\bnon[ -]?veg(?:etarian)?\b",
    "eggetarian": r"\beggetarian\b",
    "veg": r"\b(?:veg(?:etarian)?|meat[ -]?free)\b",
    "jain": r"\bjain\b",
}
TAGS = r"tree[ _-]?nuts?|peanuts?|dairy|milk|gluten|eggs?|soy(?:a)?|shellfish|nuts?"
# Include unknown words so a mixed list must also pass the clarification gate.
_MEMBER = r"(?:tree[ _-]?nuts?|[a-z]+)"
SUFFIX = re.compile(
    rf"\b({_MEMBER}(?:\s*(?:,|&|/|\band\b|\bor\b)\s*{_MEMBER})*)\s+allerg(?:y|ies)\b(?!\s+to\b)"
)
TRIGGER = r"\b(?:allergic(?: to)?|allerg(?:y|ies)(?: to)?|avoid|exclude|without|no)\s+"
AMOUNT = r"(\d{1,17}(?:,\d{3})*(?:\.\d{1,2})?)(?!\d|[.,]\d)"
PRICE = re.compile(
    r"(?P<op>under|below|less than|up to|at most|max(?:imum)?|within|budget(?: of| is)?|"
    r"no more than|don't exceed|<=|<)\s*(?:₹|rs\.?|inr)?\s*"
    + AMOUNT
    + r"(?!\s*(?:min|hour|hr|star|spice))\b"
)
CURRENCY = re.compile(r"(?:₹|rs\.?|inr)\s*" + AMOUNT + r"|\b" + AMOUNT + r"\s*(?:rupees?|inr)\b")


@dataclass(frozen=True)
class Evidence:
    text: str
    diets: list[str]
    caps: list[int]
    groups: list[str]
    tags: list[str]


def extract(text: str) -> Evidence:
    s = text.casefold().replace("’", "'")
    normalized = re.sub(DIET["nonveg"], "nonveg", s)
    diets = [k for k, v in DIET.items() if re.search(v, normalized)]
    caps = []
    for match in PRICE.finditer(s):
        amount = Decimal(match.group(2).replace(",", ""))
        strict = match["op"] in {"under", "below", "less than", "<"}
        caps.append(int(amount) - int(strict and amount == int(amount)))
    for match in CURRENCY.finditer(s):
        caps.append(int(Decimal((match[1] or match[2]).replace(",", ""))))
    # Capture suffix declarations even when another clause has its own trigger.
    clauses = SUFFIX.sub(r"avoid \1", s)
    groups = re.findall(TRIGGER + r"([^.!?;]+)", clauses)
    tags = re.findall(r"\b(" + TAGS + r")[ -]free\b", s)
    return Evidence(s, diets, caps, groups, tags)


def merge(memory: Memory, evidence: Evidence | str) -> None:
    value = extract(evidence) if isinstance(evidence, str) else evidence
    s = value.text
    c = memory.active_constraints
    diets = value.diets
    if diets:
        memory.temporary_diet_restrictions = strictest(memory.temporary_diet_restrictions, *diets)
    if "nonveg" in diets and memory.temporary_diet_restrictions != "nonveg":
        c.unresolved.add("diet")
    elif diets:
        c.unresolved.discard("diet")
    if re.search(r"\b(?:vegan|halal|kosher|cross[- ]contact|cross[- ]contamination)\b", s):
        c.unresolved.add("unsupported")
    exclusions = set(memory.temporary_allergen_restrictions)
    groups = value.groups
    tags = value.tags.copy()
    answer = "allergen" in c.unresolved and re.fullmatch(TAGS, s) is not None
    if answer:
        tags.append(s)
    unclear = False
    for group in groups:
        # A modifier can start a list ("no meat or peanuts"). Never skip the rest.
        parts = re.split(r"\s*(?:,|&|/|\band\b|\bor\b)\s*", group)
        for index, part in enumerate(parts):
            part = re.sub("^" + TRIGGER, "", part)
            if re.match(r"(?:meat|non[ -]?veg(?:etarian)?)\b", part):
                memory.temporary_diet_restrictions = strictest(
                    memory.temporary_diet_restrictions, "veg"
                )
            tags.extend(re.findall(r"\b(" + TAGS + r")\b", part))
            if re.match(
                r"(?:" + TAGS + r"|more than|less than|thanks|thank you|need|spice|spicy"
                r"|meat|non[ -]?veg(?:etarian)?)\b",
                part,
            ):
                continue
            if index and re.match(
                r"(?:under|within|below|up to|less|add|show|for|budget|please|veg)\b", part
            ):
                continue
            if re.fullmatch(r"(?:i am|i'm) (?:a )?(?:veg(?:etarian)?|jain|eggetarian)", part):
                continue
            if part and not part[0].isdigit():
                unclear = True
    if re.search(r"\ballerg\w*\b", s) and not groups:
        tags.extend(re.findall(r"\b(" + TAGS + r")\b", s))
        remainder = re.sub(
            rf"\b(?:{TAGS}|i|i'm|im|am|have|had|has|got|my|a|an|the|is|are|with|to|and|or|"
            r"severe|mild|food|please|allerg\w*)\b",
            " ",
            s,
        )
        unclear = not tags or bool(re.search(r"[a-z]{2,}", remainder))
    for raw in tags:
        if raw in ("nuts", "nut"):
            exclusions.update(("peanut", "tree_nut"))
        elif raw == "milk":
            exclusions.add("dairy")
        elif raw.startswith("tree"):
            exclusions.add("tree_nut")
        else:
            exclusions.add(allergen(raw))
    memory.temporary_allergen_restrictions = sorted(exclusions)
    if unclear:
        c.unresolved.add("allergen")
    elif answer:
        c.unresolved.discard("allergen")

    caps = value.caps.copy()
    if "budget" in c.unresolved and re.fullmatch(r"[0-9]{1,17}", s):
        caps.append(int(s))
    if re.search(r"(?:₹|\brs\b|\binr\b|budget|rupees?)", s) and not caps:
        c.unresolved.add("budget")
    if caps:
        if min(caps) < 0 or max(caps) > 92233720368547758:
            c.unresolved.add("budget")
        else:
            c.unresolved.discard("budget")
            if memory.budget is not None:
                caps.append(memory.budget)
            memory.budget = min(caps)
    eta = re.search(
        r"(under|below|less than|within|in)?\s*(\d{1,4})\s*(min(?:ute)?s?|hours?|hrs?)\b", s
    )
    if eta:
        minutes = int(eta[2]) * (60 if eta[3].startswith("h") else 1)
        memory.maximum_eta = max(0, minutes - int(eta[1] in ("under", "below", "less than")))
    spice = re.search(r"spice(?: level)?\s*(\d+)\b", s)
    if spice and int(spice[1]) > 5:
        c.unresolved.add("spice")
        spice = None
    elif spice:
        c.unresolved.discard("spice")
    if re.search(r"\b(?:less spicy|milder|less heat)\b", s):
        # Milder swaps scope the cap to the replaced cart item inside milder_options().
        if memory.detected_intent != "replace":
            ref = next(
                (d for d in memory.candidate_dishes if d.dish_id == memory.selected_dish), None
            )
            level = ref.spice_level if ref else memory.preferred_spice_level
            c.max_spice = (level if level is not None else 3) - 1
            memory.preferred_spice_level = None
    elif spice or re.search(r"\b(?:spicy|mild|hot)\b", s):
        c.max_spice = None
        memory.preferred_spice_level = (
            int(spice[1]) if spice else (1 if re.search(r"mild|not spicy|no spice", s) else 4)
        )
    if "cheaper" in s:
        last = next((d for d in memory.candidate_dishes if d.dish_id == memory.selected_dish), None)
        if last or memory.candidate_dishes:
            c.cheaper_than = (last or memory.candidate_dishes[0]).price_paise
    if "same restaurant" in s:
        c.same_restaurant = True
    if "any restaurant" in s or "other restaurant" in s:
        c.same_restaurant = False


def conditions(m: Memory) -> dict[str, Any]:
    return {
        "additional_allergens": m.temporary_allergen_restrictions,
        "additional_diet": m.temporary_diet_restrictions,
        "order_budget": m.budget,
    }


def filters(m: Memory, *, review: bool = False) -> dict[str, Any]:
    args: dict[str, Any] = {
        "diet": m.temporary_diet_restrictions,
        "exclude_allergens": m.temporary_allergen_restrictions,
        "max_price": m.budget,
        "max_eta_minutes": m.maximum_eta,
        "open_now": True,
        "limit": 50,
    }
    if not review:
        args.update(
            query=m.active_constraints.query,
            city=m.active_constraints.city,
            cuisine=m.preferred_cuisine,
            spice_level=m.preferred_spice_level,
        )
    return {k: v for k, v in args.items() if v is not None}
