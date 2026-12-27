"""Shared safety-boundary terms for soft preference memories (zero DB/agent imports)."""

import re

SAFETY_TERM = re.compile(
    r"(?i)\b(?:"
    r"veg(?:etarian)?|non[ -]?veg(?:etarian)?|jain|eggetarian|vegan|halal|kosher|"
    r"cross[- ]contact|cross[- ]contamination|"
    r"tree[ _-]?nuts?|peanuts?|dairy|milk|gluten|eggs?|soy(?:a)?|shellfish|nuts?|"
    r"allerg(?:y|ies|ic)|"
    r"budget|rupees?|inr|rs\.?|max(?:imum)?\s*(?:price|spend|budget|total)"
    r")\b|₹"
)

_CANON_BAD = re.compile(r"[^a-z0-9: _-]+")
_SPACES = re.compile(r"\s+")


def has_safety_term(text: str) -> bool:
    """True when text touches diet, allergen, or budget rules reserved for Profile."""
    return bool(SAFETY_TERM.search(text))


def normalize_key(raw: str, prefix: str = "term") -> str:
    cleaned = _CANON_BAD.sub("", raw.casefold().strip())
    cleaned = _SPACES.sub(" ", cleaned).strip()
    if not cleaned:
        return ""
    if ":" not in cleaned:
        cleaned = f"{prefix}:{cleaned}"
    return cleaned[:80]
