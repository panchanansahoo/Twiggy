"""Normalize search text only. Never infer dietary labels from words in a name."""

import re
from unicodedata import normalize

_WORDS = {
    "biriyani": "biryani",
    "briyani": "biryani",
    "biryanis": "biryani",
    "dosai": "dosa",
    "dosas": "dosa",
    "idly": "idli",
    "idlis": "idli",
    "sambhar": "sambar",
    "chili": "chilli",
    "chillies": "chilli",
    "vegetarian": "veg",
    "dessert": "desserts",
    "sweets": "desserts",
    "schezhuan": "schezwan",
    "szechuan": "schezwan",
}
_PHRASES = {
    "southindian": "south indian",
    "northindian": "north indian",
    "streetfood": "street food",
    "sea food": "seafood",
    "indo chinese": "chinese",
    "healthy food": "healthy",
    "gol gappa": "pani puri",
    "golgappa": "pani puri",
    "panipuri": "pani puri",
}


def terms(text: str) -> str:
    tokens = re.findall(r"[^\W_]+", normalize("NFKC", text).casefold())
    phrase = " ".join(_WORDS.get(word, word) for word in tokens)
    return _PHRASES.get(phrase, phrase)


def matches(needle: str | None, *labels: str) -> bool:
    if needle is None:
        return True
    normalized = terms(needle)
    return bool(normalized) and any(normalized in terms(label) for label in labels)
