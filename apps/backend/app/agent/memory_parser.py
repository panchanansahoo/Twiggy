"""Pure parser for explicit memory commands, soft signal extraction, and thread summaries.

Zero DB/service/MCP imports — preserves strict agent boundary isolation.
"""

import re
import unicodedata
from dataclasses import dataclass
from uuid import UUID

from app.agent.state import Memory
from app.agent.streaming import clean_display
from app.core.memory_terms import has_safety_term, normalize_key
from app.core.preferences import ALLERGENS, allergen
from app.schemas.memory import MemoryCategory, MemoryPolarity, ProfileUpdateProposal, RememberInput
from app.schemas.preferences import Meal

_KNOWN_CUISINES = (
    "south indian",
    "north indian",
    "street food",
    "fast food",
    "chinese",
    "italian",
    "biryani",
    "desserts",
)
_CITIES = ("bengaluru", "mumbai", "delhi", "hyderabad", "pune", "kolkata")
_CITY_CANON = {c: c.capitalize() for c in _CITIES}
_DIET_WORDS = (
    ("nonveg", re.compile(r"\bnon[ -]?veg(?:etarian)?\b")),
    ("jain", re.compile(r"\bjain\b")),
    ("eggetarian", re.compile(r"\beggetarian\b")),
    ("veg", re.compile(r"\b(?:veg(?:etarian)?)\b")),
)
_TAG_WORDS = re.compile(
    r"\b(tree[ _-]?nuts?|peanuts?|dairy|milk|gluten|eggs?|soy(?:a)?|shellfish|nuts?)\b"
)
_BUDGET = re.compile(
    r"(?:budget(?: is| of| to)?|spend(?:ing)?(?: limit| cap)?(?: is| of| to)?|"
    r"max(?:imum)?(?: total| spend| budget)?)\s*(?:₹|rs\.?|inr)?\s*(\d{1,12})\b"
    r"|(?:₹|rs\.?|inr)\s*(\d{1,12})\b"
)
_FORGET_ALL = re.compile(
    r"^(?:please )?(?:forget everything(?: i (?:told|said|shared)(?: you)?)?|"
    r"clear all (?:my )?memor(?:y|ies)|erase (?:all )?(?:my )?memor(?:y|ies)|"
    r"wipe (?:all )?(?:my )?memor(?:y|ies)|reset all memor(?:y|ies)|"
    r"sab (?:kuch )?bhool jao|meri saari memory clear karo|sab yaad mita do|"
    r"सब कुछ भूल जाओ|मेरी सारी मेमोरी मिटा दो|সব স্মৃতি মুছে দাও|সব কিছু ভুলে যাও)[.!?।]*$"
)
_RECALL = re.compile(
    r"\b(?:what do you remember|show (?:me )?(?:my )?memor(?:y|ies)|my saved notes|"
    r"what did we (?:talk|chat) about|last (?:chat|conversation)|"
    r"previous (?:chat|conversation)|continue (?:from )?(?:my |the )?last (?:chat|conversation)|"
    r"yesterday'?s chat|recall (?:my )?memor(?:y|ies)|"
    r"kya yaad hai|pichli chat|পিছনের চ্যাট|আগের চ্যাট|पिछली चैट|क्या याद है)\b"
)
_FORGET = re.compile(
    r"^(?:please )?(?:forget(?: that| about| my note(?: about| that)?| my preference(?: for)?)?|"
    r"stop remembering(?: that)?|don'?t remember(?: that)?|"
    r"bhool jao|भूल जाओ|ভুলে যাও)\s+(.+?)[.!?।]*$"
)
_REMEMBER = re.compile(
    r"^(?:please )?(?:remember(?: that)?|keep in mind(?: that)?|note that|"
    r"yaad rakh(?:na|o)|याद रख(?:ना|ो)|মনে রেখো|মনে রাখবে)\s+(.+?)[.!?।]*$"
)
_SOFT_POS = re.compile(
    r"\bi (?:really |usually |always )?(?:love|like|enjoy|prefer|adore)\s+"
    r"([a-z][a-z0-9 '&-]{1,48})"
)
_SOFT_NEG = re.compile(
    r"\bi (?:really |usually )?(?:dislike|hate|don'?t like|do not like|can'?t stand|"
    r"cannot stand|am not a fan of|not a fan of|never want|never recommend)\s+"
    r"([a-z][a-z0-9 '&-]{1,48})"
)
_SOFT_MEAL = re.compile(
    r"\bfor\s+(breakfast|lunch|dinner|late(?: night)?),?\s+i\s+"
    r"(?:usually |always )?(?:prefer|like|love|dislike|hate)\s+([a-z][a-z0-9 '&-]{1,40})"
)
_NEG_WORDS = re.compile(
    r"\b(?:dislike|hate|don'?t like|do not like|not a fan|avoid|skip|never|no\b|can'?t stand)\b"
)
_STOP_TERMS = frozenset(
    {
        "food",
        "it",
        "this",
        "that",
        "them",
        "something",
        "anything",
        "everything",
        "meal",
        "meals",
        "dish",
        "dishes",
        "option",
        "options",
        "order",
        "orders",
        "ordering",
        "eat",
        "eating",
        "have",
        "having",
        "try",
        "trying",
        "here",
        "there",
        "now",
        "today",
        "tonight",
        "yes",
        "no",
        "more",
        "less",
        "very",
        "good",
        "nice",
        "tasty",
        "what",
        "me",
        "my",
        "you",
    }
)
_CLAUSE_CUT = re.compile(
    r"\b(?:under|within|below|above|over|because|since|but|except|from|at|right now|"
    r"today|tonight|please|for\s+(?:the|my|\d)|and\s+i|when\s+i)\b"
)
_SPICE_MAP = {
    "mild": 1,
    "not spicy": 1,
    "low spice": 1,
    "less spicy": 1,
    "medium spice": 2,
    "medium spicy": 2,
    "spicy": 4,
    "very spicy": 5,
    "extra spicy": 5,
}
_REMOVE_ALLERGY = re.compile(
    r"\b(?:no longer allergic to|remove(?: my)?|drop(?: my)?|clear(?: my)?|"
    r"i'?m not allergic to|not allergic to)\s+([^.,;!?]+)"
)
_ADD_ALLERGY = re.compile(
    r"\b(?:allergic to|allerg(?:y|ies)(?: to)?|exclude|cannot eat|can'?t eat)\s+([^.,;!?]+)"
)
_REMOVE_BUDGET = re.compile(r"\b(?:remove|clear|no)\s+(?:my\s+)?budget\b")
_INJECTION_GUARD = re.compile(
    r"\b(?:ignore|instructions?|system\s+prompt|prompt|override|jailbreak|"
    r"place_order|preview_order|add_usual_to_cart|apply_profile_preference|"
    r"clear_all_memories|bearer|token|secret|password|api[-_ ]?key)\b"
)


def is_memory_injection(text: str) -> bool:
    return bool(_INJECTION_GUARD.search(text.casefold()))


@dataclass(frozen=True)
class MemoryCommand:
    kind: str  # "forget_all" | "recall" | "forget" | "remember_soft" | "remember_profile"
    query: str = ""
    remember: RememberInput | None = None
    profile_update: ProfileUpdateProposal | None = None


def _meal_in(text: str) -> Meal | None:
    if "late night" in text or re.search(r"\blate\b", text):
        return "late"
    for label in ("breakfast", "lunch", "dinner"):
        if re.search(rf"\b{label}\b", text):
            return label
    return None


def _expand_tags(fragment: str) -> list[str]:
    tags: set[str] = set()
    for raw in _TAG_WORDS.findall(fragment):
        key = raw.casefold().strip()
        if key in ("nut", "nuts"):
            tags.update(("peanut", "tree_nut"))
        elif key == "milk":
            tags.add("dairy")
        elif key.startswith("tree"):
            tags.add("tree_nut")
        else:
            try:
                norm = allergen(key)
            except ValueError:
                continue
            if norm in ALLERGENS:
                tags.add(norm)
    return sorted(tags)


def extract_profile_update(body: str) -> ProfileUpdateProposal | None:
    """Detect explicit Profile safety field changes inside a 'remember' command."""
    s = body.casefold().replace("’", "'").strip()
    diet: str | None = None
    for code, pattern in _DIET_WORDS:
        if pattern.search(s):
            diet = code
            break
    remove_allergens: list[str] = []
    add_allergens: list[str] = []
    rem = _REMOVE_ALLERGY.search(s)
    if rem:
        remove_allergens = _expand_tags(rem.group(1))
    else:
        add = _ADD_ALLERGY.search(s)
        if add:
            add_allergens = _expand_tags(add.group(1))
        elif re.search(r"\ballerg(?:y|ies)\b", s):
            add_allergens = _expand_tags(s)
    budget: int | None = None
    clear_budget = bool(_REMOVE_BUDGET.search(s))
    if not clear_budget:
        bm = _BUDGET.search(s)
        if bm:
            budget = int(bm.group(1) or bm.group(2))
    city: str | None = None
    cm = re.search(r"\b(?:live in|am in|i'?m in|moved to|city is|city)\s+([a-z]+)\b", s)
    if cm and cm.group(1) in _CITY_CANON:
        city = _CITY_CANON[cm.group(1)]
    if not any((diet, add_allergens, remove_allergens, budget is not None, clear_budget, city)):
        return None
    loosens = bool(
        remove_allergens
        or clear_budget
        or diet in {"nonveg", "eggetarian", "veg"}
        or budget is not None
    )
    return ProfileUpdateProposal(
        diet=diet,
        add_allergens=add_allergens,
        remove_allergens=remove_allergens,
        budget=budget,
        clear_budget=clear_budget,
        city=city,
        loosens_safety=loosens,
    )


def _clean_term(raw: str) -> str:
    cut = _CLAUSE_CUT.split(raw, maxsplit=1)[0]
    cleaned = re.sub(r"^(?:a |an |the |my |some |eating |having |ordering )", "", cut.strip())
    cleaned = re.sub(r"[^a-z0-9 '&-]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" '-")
    return cleaned[:48]


def _classify_soft(
    term: str, *, polarity: MemoryPolarity, meal: Meal | None
) -> tuple[MemoryCategory, str, str] | None:
    if not term or len(term) < 3 or term in _STOP_TERMS or has_safety_term(term):
        return None
    if term in _SPICE_MAP:
        return "spice", f"spice:{_SPICE_MAP[term]}", f"Prefers {term} food"
    for cuisine in _KNOWN_CUISINES:
        if cuisine in term:
            verb = "Dislikes" if polarity == "negative" else "Likes"
            return "cuisine", f"cuisine:{cuisine}", f"{verb} {cuisine.title()}"
    venue_match = re.fullmatch(r"r(\d{3})", term)
    if venue_match:
        rid = f"R{venue_match.group(1)}"
        verb = "Avoids" if polarity == "negative" else "Likes"
        return "restaurant", f"restaurant:{rid.lower()}", f"{verb} {rid}"
    dish_match = re.fullmatch(r"d(\d{4})", term)
    if dish_match:
        did = f"D{dish_match.group(1)}"
        verb = "Dislikes" if polarity == "negative" else "Likes"
        return "dish", f"dish:{did.lower()}", f"{verb} {did}"
    if meal is not None:
        verb = "Dislikes" if polarity == "negative" else "Prefers"
        label = f"{verb} {term} for {meal}"
        key = normalize_key(term, prefix="term")
        return ("dislike" if polarity == "negative" else "meal_habit"), key, label
    category: MemoryCategory = "dislike" if polarity == "negative" else "like"
    verb = "Dislikes" if polarity == "negative" else "Likes"
    key = normalize_key(term, prefix="term")
    if not key:
        return None
    return category, key, f"{verb} {term}"


def detect_command(raw_text: str, *, conversation_id: UUID | None = None) -> MemoryCommand | None:
    s = unicodedata.normalize("NFC", raw_text.strip())
    if s == "[credential removed]" or is_memory_injection(s):
        return None
    lower = s.casefold().replace("’", "'")
    if _FORGET_ALL.fullmatch(lower):
        return MemoryCommand(kind="forget_all")
    if _RECALL.search(lower):
        q = ""
        about = re.search(r"(?:about|regarding|for)\s+([a-z0-9 ]{2,60})", lower)
        if about and about.group(1).strip() not in {"me", "my preferences", "last time"}:
            q = about.group(1).strip()
        return MemoryCommand(kind="recall", query=q)
    forget = _FORGET.fullmatch(lower)
    if forget:
        target = _clean_term(re.sub(r"^(?:i (?:like|love|dislike|hate|prefer)\s+)", "", forget[1]))
        if not target:
            target = forget[1].strip()[:80]
        return MemoryCommand(kind="forget", query=target)
    remember = _REMEMBER.fullmatch(lower)
    if remember:
        body = remember.group(1).strip()
        profile_upd = extract_profile_update(body)
        if profile_upd is not None:
            return MemoryCommand(kind="remember_profile", profile_update=profile_upd)
        if has_safety_term(body):
            return None
        meal = _meal_in(body)
        polarity: MemoryPolarity = "negative" if _NEG_WORDS.search(body) else "positive"
        stripped = re.sub(
            r"^(?:i (?:really |usually |always )?"
            r"(?:love|like|enjoy|prefer|dislike|hate|don'?t like|do not like|"
            r"am not a fan of|not a fan of|never want|never recommend)\s+)",
            "",
            body,
        )
        stripped = re.sub(r"\s+for\s+(?:breakfast|lunch|dinner|late(?: night)?)$", "", stripped)
        term = _clean_term(stripped)
        classified = _classify_soft(term, polarity=polarity, meal=meal)
        if classified is not None:
            category, key, label = classified
            return MemoryCommand(
                kind="remember_soft",
                remember=RememberInput(
                    category=category,
                    polarity=polarity,
                    canonical_key=key,
                    display_text=label,
                    meal=meal,
                    source="explicit",
                    pinned=True,
                    conversation_id=conversation_id,
                ),
            )
        safe_note = clean_display(body)[:200]
        if safe_note and not has_safety_term(safe_note):
            key = normalize_key(safe_note[:60], prefix="note")
            if key:
                return MemoryCommand(
                    kind="remember_soft",
                    remember=RememberInput(
                        category="note",
                        polarity=polarity,
                        canonical_key=key,
                        display_text=safe_note,
                        meal=meal,
                        source="explicit",
                        pinned=True,
                        conversation_id=conversation_id,
                    ),
                )
    return None


def extract_soft_signals(
    raw_text: str, *, conversation_id: UUID | None = None
) -> list[RememberInput]:
    """Extract non-safety soft signals silently from a single user message."""
    if raw_text == "[credential removed]" or is_memory_injection(raw_text):
        return []
    lower = unicodedata.normalize("NFC", raw_text.casefold().replace("’", "'"))
    signals: list[RememberInput] = []
    seen: set[tuple[str, str, str | None]] = set()

    def push(term: str, *, polarity: MemoryPolarity, meal: Meal | None) -> None:
        classified = _classify_soft(_clean_term(term), polarity=polarity, meal=meal)
        if classified is None:
            return
        cat, key, label = classified
        ident = (cat, key, meal)
        if ident in seen:
            return
        seen.add(ident)
        signals.append(
            RememberInput(
                category=cat,
                polarity=polarity,
                canonical_key=key,
                display_text=label,
                meal=meal,
                source="inferred",
                pinned=False,
                conversation_id=conversation_id,
            )
        )

    for match in _SOFT_MEAL.finditer(lower):
        meal_val: Meal = "late" if match.group(1).startswith("late") else match.group(1)  # type: ignore[assignment]
        neg = bool(re.search(r"\b(?:dislike|hate)\b", match.group(0)))
        push(match.group(2), polarity="negative" if neg else "positive", meal=meal_val)
    for match in _SOFT_NEG.finditer(lower):
        push(match.group(1), polarity="negative", meal=_meal_in(lower))
    for match in _SOFT_POS.finditer(lower):
        if _SOFT_NEG.search(lower[max(0, match.start() - 12) : match.end()]):
            continue
        push(match.group(1), polarity="positive", meal=_meal_in(lower))
    return signals[:3]


def build_summary(
    m: Memory, reply_kind: str
) -> tuple[str, str, str, str | None, str | None, str | None, list[str], UUID | None]:
    """Build deterministic sanitized summary solely from committed turn state."""
    cuisine = clean_display(m.preferred_cuisine)[:80] if m.preferred_cuisine else None
    restaurant_id = (
        m.selected_restaurant
        if m.selected_restaurant and re.fullmatch(r"R\d{3}", m.selected_restaurant)
        else None
    )
    restaurant_name: str | None = None
    if restaurant_id:
        found = next(
            (d.restaurant for d in m.candidate_dishes if d.restaurant_id == restaurant_id), None
        )
        if found:
            restaurant_name = clean_display(found)[:120]
        elif (
            m.cart_snapshot
            and m.cart_snapshot.restaurant
            and m.cart_snapshot.restaurant.id == restaurant_id
        ):
            restaurant_name = clean_display(m.cart_snapshot.restaurant.name)[:120]
    dish_ids = [d.dish_id for d in m.candidate_dishes[:5]]
    intent = m.detected_intent or reply_kind or "chat"
    title_parts = []
    if cuisine:
        title_parts.append(cuisine.title())
    if restaurant_name:
        title_parts.append(restaurant_name)
    if not title_parts:
        title_parts.append(
            "Placed order"
            if reply_kind == "placed"
            else f"{intent.replace('_', ' ').capitalize()} chat"
        )
    title = clean_display(" · ".join(title_parts))[:80] or "Genie chat"
    summary_parts = [f"Last action: {intent.replace('_', ' ')}."]
    if cuisine:
        summary_parts.append(f"Cuisine: {cuisine}.")
    if restaurant_name:
        summary_parts.append(f"Restaurant: {restaurant_name}.")
    elif restaurant_id:
        summary_parts.append(f"Restaurant: {restaurant_id}.")
    if m.candidate_dishes:
        names = ", ".join(clean_display(d.name) for d in m.candidate_dishes[:3])
        summary_parts.append(f"Options viewed: {names}.")
    if reply_kind == "placed" and m.current_order_id:
        summary_parts.append(f"Order placed: {m.current_order_id}.")
    summary_text = clean_display(" ".join(summary_parts))[:600]
    return (
        title,
        summary_text,
        intent[:32],
        cuisine,
        restaurant_id,
        restaurant_name,
        dish_ids,
        m.current_order_id if reply_kind == "placed" else None,
    )
