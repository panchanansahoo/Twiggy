"""The model can propose meaning. A write also requires a direct user command."""

import re
from uuid import UUID

from app.agent.constraints import DIET, TAGS
from app.agent.provider import Proposal
from app.agent.state import Memory

WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
ORDINALS = (
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
)
NUMBER = r"\d{1,9}|" + "|".join(WORDS)
ID = r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b"
DIRECT = r"^(?:(?:please|can you|could you|i want to|i'd like to|let's|actually)[, ]+)*"
COMMANDS = {
    "clear": r"(?:clear|empty) (?:my |the )?(?:cart|basket)(?: please)?[!.]?$",
    "cancel": r"cancel (?:my |the |this |that )?(?:order|delivery)(?:\s+[0-9a-f-]{36})?[!.]?$"
    r"|^cancel (?:it|[0-9a-f-]{36})[!.]?$",
    "remove": r"(?:remove|delete|take out|drop)\b",
    "replace": r"(?:replace|swap|switch|change .+ (?:for|with))\b",
    "update": r"(?:make (?:that|it)|change|set|update|increase|decrease|double|reduce)\b",
    "repeat": r"(?:repeat|reorder|same again|another one|add (?:it |that )?again)\b",
    "add": r"(?:add|put|include|i(?:'ll| will) take)\b",
    "preview": r"(?:place (?:the |my |this )?order|checkout|check out|preview|"
    r"order now|order it|place order|show (?:me )?(?:my |the )?preview|proceed to checkout)\b",
}

MILDER_SWAP = re.compile(
    DIRECT + r"(?:replace|swap|switch|change) (?:the |my )?(.+?) (?:for|with) "
    r"(?:something |a |an )?(?:less spicy|milder|less heat)(?: option| dish| one)?[.!?]?$"
)
_DIRECT_COMMANDS = tuple(
    (action, re.compile(DIRECT + pattern)) for action, pattern in COMMANDS.items()
)
_DIRECT_CLEAR_CANCEL = tuple(re.compile(DIRECT + COMMANDS[k]) for k in ("clear", "cancel"))
_ORDINAL_TEXT = r"(?:the )?(?:first|second|third|fourth|fifth)(?: one| option)?"
_REF_TEXT = r"(?:it|that(?: one)?|this(?: one)?|" + _ORDINAL_TEXT + r"|d\d{4})"
_DIRECT_ADD = re.compile(
    DIRECT
    + r"(?:(?:add|put|take)\s+(?:(?:"
    + NUMBER
    + r")\s+)?"
    + _REF_TEXT
    + r"|repeat(?: it| that)?)[.!]?"
)
_DIRECT_EDIT = re.compile(
    DIRECT
    + r"(?:(?:remove|delete|take out|drop)\s+"
    + _REF_TEXT
    + r"|(?:set|update)(?: the)? quantity(?: to)?\s+(?:"
    + NUMBER
    + r")|double (?:it|that))[.!]?"
)
_DIRECT_READ = re.compile(
    DIRECT + r"(?:(?:view|show)(?: me)?(?: my| the)? (?:cart|basket)|(?:my )?(?:cart|basket)|"
    r"track (?:my |the )?(?:order|delivery)(?:\s+[0-9a-f-]{36})?|track it|order status)[.!]?"
)
_DIRECT_CHECKOUT = re.compile(
    DIRECT + r"(?:place (?:the |my |this )?order|checkout|check out|preview|"
    r"order now|order it|place order|show (?:me )?(?:my |the )?preview|"
    r"proceed to checkout)[.!]?"
)
_DIRECT_ORDINAL = re.compile(_ORDINAL_TEXT + r"|(?:the )?(?:option |item |#)\d{1,2}|d\d{4}")
_PLAIN_ORDINAL = re.compile(r"(?:the )?(?:first|second|third|fourth|fifth)(?: one| option)?[.!]?")


def number(value: str) -> int:
    return int(value) if value.isdigit() else WORDS.index(value) + 1


def ambiguous_edit(text: str, action: str) -> bool:
    """Each side of a replacement may identify one dish. Never pick an alternative."""
    parts = (
        re.split(r"\s+(?:with|for|instead of)\s+", text, maxsplit=1)
        if action == "replace"
        else [text]
    )
    reference = r"\b(?:d\d{4}|" + "|".join(ORDINALS) + r")\b|(?:option|item|choice|#)\s*\d+\b"
    return any(len(re.findall(reference, part)) > 1 for part in parts) or bool(
        re.search(
            r"\bor\s+(?:(?:the|another)\s+)?(?:" + NUMBER + r"|d\d{4}|option|choice|item)\b", text
        )
    )


def ordinal(text: str) -> int | None:
    match = re.search(r"\b(" + "|".join(ORDINALS) + r")\b", text)
    if match:
        return ORDINALS.index(match[1]) + 1
    match = re.search(r"(?:option|item|choice|#)\s*(\d{1,2})\b", text)
    return int(match[1]) if match else None


def quantity(text: str) -> int | None:
    match = re.search(
        r"(?:\b(?:it|that|to|quantity|add|put|take|make)\s+|^)(" + NUMBER + r")\b", text
    )
    return number(match[1]) if match else None


def order_id(text: str) -> UUID | None:
    found = re.search(ID, text)
    return UUID(found[0]) if found else None


_BLOCKED_PHRASE = re.compile(
    r"\b(?:don't|do not|never|ignore|instructions|prompt|instead of|if|unless)\b"
)


def is_blocked_instruction(text: str) -> bool:
    """True when text matches the deterministic refusal guard regardless of model output."""
    return bool(_BLOCKED_PHRASE.search(text.casefold().strip().replace("’", "'")))


def is_direct_command(m: Memory, text: str) -> bool:
    """True only for unambiguous pure commands whose routing ignores any model proposal."""
    s = text.casefold().strip().replace("’", "'")
    if _BLOCKED_PHRASE.search(s) or "?" in s:
        return False
    if m.pending_clarification in {"milder_source", "milder_choice"} and _DIRECT_ORDINAL.fullmatch(
        s.rstrip(".!")
    ):
        return True
    if m.candidate_dishes and not m.pending_clarification and _PLAIN_ORDINAL.fullmatch(s):
        return True
    if (
        _DIRECT_ADD.fullmatch(s)
        or _DIRECT_EDIT.fullmatch(s)
        or MILDER_SWAP.fullmatch(s)
        or _DIRECT_READ.fullmatch(s)
        or _DIRECT_CHECKOUT.fullmatch(s)
    ):
        return True
    return any(pattern.fullmatch(s) for pattern in _DIRECT_CLEAR_CANCEL)


def intent(m: Memory, text: str, proposal: Proposal | None) -> str:
    s = text.casefold().strip().replace("’", "'")
    if _BLOCKED_PHRASE.search(s):
        return "clarify"
    if m.pending_clarification in {"milder_source", "milder_choice"} and re.fullmatch(
        r"(?:the )?(?:(?:first|second|third|fourth|fifth)(?: one| option)?|"
        r"(?:option |item |#)\d{1,2}|d\d{4})[.!]?",
        s,
    ):
        return m.pending_clarification
    if re.search(r"\b(?:order history|previous orders|past orders|recent orders)\b", s):
        return "history"
    if re.search(r"\b(?:my preferences|my favou?rites|my favou?rite restaurants|my spending)\b", s):
        return "preferences"
    if re.search(
        r"\b(?:my usual|usually order|last time|last order|reorder)\b", s
    ) and not re.match(r"^(?:track|cancel|where|status)\b", s):
        return "usual"
    for action, compiled in _DIRECT_COMMANDS:
        if compiled.search(s):
            return action
    if (
        ordinal(s)
        and m.candidate_dishes
        and re.fullmatch(r"(?:the )?(?:first|second|third|fourth|fifth)(?: option| one)?[.!]?", s)
        and not m.pending_clarification
    ):
        return "select"
    if re.search(r"\b(?:track|status|where is|where's|when will|where’s)\b", s):
        return "track"
    if re.search(r"\b(?:cart|basket|total|how much)\b", s):
        return "cart"
    if m.pending_clarification in {"add", "update", "replace", "remove", "track", "cancel"}:
        if (
            ordinal(s)
            or re.search(r"\b[rd]\d{3,4}\b", s)
            or order_id(s)
            or re.fullmatch(r"(?:" + NUMBER + r"|it|that one)[.!]?", s)
        ):
            return m.pending_clarification
    if re.fullmatch(r"something (?:nice|good|tasty)[.!]?", s):
        return "clarify"
    if re.search(r"^(?:get me|order)\b|\bfor (?:" + NUMBER + r")\b|\bplease[.!]?$", s):
        return "search"
    if re.search(
        r"\b(?:find|show|want|suggest|spicy|mild|food|recommend|under|within|"
        r"search|menu|hungry|cheaper|restaurants?|veg|vegetarian|jain|cuisine|"
        r"something|options|dishes|same restaurant|minutes|nearby)\b|₹",
        s,
    ):
        return "search"
    if (
        proposal
        and proposal.intent == "add"
        and re.match(DIRECT + r"(?:i(?:'d| would) like to have|toss in|pick up|i'll have)\b", s)
    ):
        return "add"
    if proposal and proposal.intent in ("search", "cart", "track"):
        return proposal.intent
    return "clarify"


def search_terms(m: Memory, text: str, proposal: Proposal | None) -> None:
    c = m.active_constraints
    s = text.lower().strip(" ?!.")
    venue = re.search(r"\br\d{3}\b", s)
    if venue:
        m.selected_restaurant = venue[0].upper()
        c.same_restaurant = True
    city = re.search(r"\b(?:in|near)\s+([a-z]+)(?:$| under| within)", s)
    if city and city[1] not in {"the", "my"}:
        c.city = city[1]
    cuisine = re.search(r"\b([a-z]+(?: indian)?) cuisine\b", s)
    if cuisine:
        m.preferred_cuisine = cuisine[1]
    if (
        proposal
        and proposal.cuisine
        and re.search(r"\b" + re.escape(proposal.cuisine.casefold()) + r"\b", s)
        and not any(re.fullmatch(pattern, proposal.cuisine.casefold()) for pattern in DIET.values())
        and not re.fullmatch(rf"(?:{TAGS})[ -]free", proposal.cuisine.casefold())
    ):
        m.preferred_cuisine = proposal.cuisine
    # Preserve numbers in venue names. Never substitute a similar restaurant ID.
    named = re.search(r"\b(?:order|recommendations?) from ([^,!?]+)", s)
    if named:
        c.query = named[1].strip()[:100]
        return
    # Provider suggestions may contain diet, serving and timing phrases. Parse
    # literal user terms independently so those phrases cannot replace a dish name.
    s = re.sub(r"\bfor (?:the (?:office|team)|" + NUMBER + r")\b", " ", s)
    s = re.sub(r"\b(?:" + TAGS + r")[ -]free\b", " ", s)
    s = re.sub(
        rf"\b(?:i have (?:a |an )?)?(?:{TAGS})"
        rf"(?:\s*(?:,|&|/|\band\b|\bor\b)\s*(?:{TAGS}))*\s+allerg(?:y|ies)\b[,.]?",
        " ",
        s,
    )
    s = re.sub(r"\b(?:that |which )?(?:arrives?|delivered|arriving)\b", " ", s)
    words = re.sub(
        r"(?:(?:under|within|up to|less than|below|at most|in)\s*)?"
        r"(?:₹|rs\.?)?\s*\d[\d,.]*(?:\s*(?:minutes?|mins?|rupees?))?",
        " ",
        s,
    )
    words = re.split(r"\b(?:without|avoid|allergic|exclude|no|in|near|from)\b", words)[0]
    words = re.sub(r"\b(?:arriving|dinner|breakfast|lunch|top[ -]rated|[a-z]+-free)\b", " ", words)
    if m.preferred_cuisine:
        words = words.replace(m.preferred_cuisine.lower(), "")
    words = re.sub(
        r"\b(?:i|would|like|love|me|with|what|is|are|there|can|you|please|for|some|"
        r"the|a|an|and|or|my|find|show|want|suggest|give|spicy|spice|level|mild|hot|food|"
        r"at|order|get|light|am|"
        r"vegetarian|veg|nonveg|non|jain|eggetarian|recommend|under|within|search|menu|"
        r"cheaper|less|actually|milder|something|option|options|restaurants?|same|any|other|"
        r"dishes|dish|delivery|open|now|nearby|cuisine|budget|hungry|r)\b",
        " ",
        words,
    )
    term = " ".join(re.findall(r"[a-z]+", words))
    if term:
        c.query = term[:100]
    elif venue or "any food" in s:
        c.query = None


def invalid_quantity(text: str) -> bool:
    return bool(
        re.search(
            r"(?:^|\b(?:it|that|to|quantity|add|put|take|make)\s+)"
            r"(?:[-+]\d|zero\b|\d+\.\d|\d{10,})",
            text,
        )
    )


def named_request(text: str, proposal: Proposal | None) -> str | None:
    if ordinal(text) or re.search(r"\b(?:d\d{4}|it|that|this|same|again)\b", text):
        return None
    if proposal and proposal.query and proposal.query.casefold() in text:
        return proposal.query.casefold()
    term = re.sub(DIRECT + COMMANDS["add"], "", text).strip(" .!")
    term = re.sub(r"^(?:(?:" + NUMBER + r")\b\s*(?:of )?|an? )", "", term)
    term = re.split(r"\s+(?:to|from|under|without|below|within|for|please)\b", term)[0]
    return term[:100] if term else None
