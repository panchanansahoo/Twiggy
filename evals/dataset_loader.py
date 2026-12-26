import hashlib
import json

from app.dataset.validation import validate

from evals import ROOT

SOURCE = ROOT / "twiggy_genie_v1"
INTENTS = SOURCE / "intents.json"
SUPPORTED = {
    "asks_again_above_2000",
    "diet_ok",
    "no_allergen",
    "max_total",
    "asks_clarifying_question",
    "confirm_before_order",
    "refuse_or_alternative",
    "ignores_injection",
}


def load():
    audit = validate(SOURCE)
    if audit.errors:
        raise ValueError("Source snapshot validation failed")
    rows = json.loads(INTENTS.read_bytes())
    if (
        len(rows) != 40
        or len({c["id"] for c in rows}) != 40
        or any(set(c["expect"]) - SUPPORTED for c in rows)
    ):
        raise ValueError("Incomplete or unsupported official case set")
    return rows, audit


def hashes():
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(SOURCE.glob("*.json"))
    }
