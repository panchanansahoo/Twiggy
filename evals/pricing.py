"""USD per million tokens. No assumption about credits or free tiers."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path


def rates_for(provider, model, path):
    rates = json.loads(Path(path).read_text("utf8")).get(f"{provider}/{model}")
    if not rates or any(rates.get(k) is None for k in ("input", "output", "date")):
        return None
    date.fromisoformat(rates["date"])
    for key in ("input", "output"):
        number = Decimal(str(rates[key]))
        if not number.is_finite() or number < 0:
            raise ValueError("Invalid token price")
    return rates


def price(inputs, outputs, rates):
    if inputs is None or outputs is None or rates is None:
        return None
    return format(
        (inputs * Decimal(str(rates["input"])) + outputs * Decimal(str(rates["output"])))
        / 1_000_000,
        "f",
    )
