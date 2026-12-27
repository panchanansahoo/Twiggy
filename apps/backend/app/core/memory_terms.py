"""Shared safety-boundary terms for soft preference memories (zero DB/agent imports)."""

import re

SAFETY_TERM = re.compile(
    r"(?i)\b(?:"
    r"veg(?:etarian)?|non[ -]?veg(?:etarian)?|jain|eggetarian|vegan|halal|kosher|"
    r"shakahari|mansahari|cross[- ]contact|cross[- ]contamination|"
    r"tree[ _-]?nuts?|peanuts?|moongfali|mungfali|china[ _-]?badam|"
    r"dairy|milk|doodh|dudh|gluten|eggs?|anda|ande|soy(?:a)?|shellfish|nuts?|"
    r"allerg(?:y|ies|ic)|"
    r"budget|rupees?|rupaye|rupaiye|taka|inr|rs\.?|max(?:imum)?\s*(?:price|spend|budget|total)"
    r")\b|₹|"
    r"शाकाहारी|मांसाहारी|जैन|अंडा|अंडे|मूंगफली|मेवा|दूध|डेयरी|ग्लूटेन|सोया|शेलफिश|"
    r"एलर्जी|एलर्जिक|बजट|रुपये|रुपए|प्याज|लहसुन|"
    r"নিরামিষ|আমিষ|জৈন|ডিম|চিনাবাদাম|বাদাম|দুধ|দুগ্ধ|গ্লুটেন|সয়া|সয়া|"
    r"চিংড়ি|চিংড়ি|শেলফিশ|অ্যালার্জি|এলার্জি|বাজেট|টাকা|রুপি|পেঁয়াজ|পেঁয়াজ|রসুন"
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
