"""Read each file once, then check both serializations before allowing any writes."""

import csv
import io
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.dataset.schema import DishRow, IntentRow, RestaurantRow

DEFAULT_SOURCE = Path(__file__).resolve().parents[4] / "twiggy_genie_v1"
# Dataset v1 coverage from its README. These are interchange constraints, not seed data.
RESTAURANT_IDS = {f"R{i:03}" for i in range(1, 121)}
DISH_IDS = {f"D{i:04}" for i in range(1, 3001)}
INTENT_IDS = {str(i) for i in range(1, 41)}
MAX_BYTES = 4 * 1024 * 1024


@dataclass
class Validation:
    files: dict[str, bytes] = field(default_factory=dict, repr=False)
    restaurants: dict[str, RestaurantRow] = field(default_factory=dict, repr=False)
    dishes: dict[str, DishRow] = field(default_factory=dict, repr=False)
    intents: dict[str, IntentRow] = field(default_factory=dict, repr=False)
    errors: list[dict[str, object]] = field(default_factory=list)
    warnings: dict[str, object] = field(default_factory=dict)

    def error(self, source: str, code: str, **details: object) -> None:
        self.errors.append({"source": source, "code": code, **details})

    def report(self) -> dict[str, object]:
        return {
            "valid": not self.errors,
            "canonical": "json",
            "sha256": {name: sha256(data).hexdigest() for name, data in self.files.items()},
            "counts": {
                "restaurants": len(self.restaurants),
                "dishes": len(self.dishes),
                "cities": len({r.city for r in self.restaurants.values()}),
                "cuisines": len({r.cuisine for r in self.restaurants.values()}),
                "allergens": len({tag for d in self.dishes.values() for tag in d.allergens}),
                "dish_allergens": sum(len(d.allergens) for d in self.dishes.values()),
                "intents": len(self.intents),
            },
            "warnings": self.warnings,
            "error_count": len(self.errors),
            "errors": self.errors[:100],
        }


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def _json_number(value: str) -> Decimal:
    if len(value) > 48:
        raise ValueError("invalid number")
    number = Decimal(value)
    scale = number.as_tuple().exponent
    if not isinstance(scale, int) or not -32 <= scale <= 32:
        raise ValueError("invalid numeric scale")
    return number


def _csv_record(row: dict[str, str]) -> dict[str, object]:
    """CSV has no native types. Convert only the explicitly typed source columns."""
    result: dict[str, object] = {}
    for field_name, value in row.items():
        if field_name in {"price_band", "prep_minutes", "spice_level"}:
            if not re.fullmatch(r"[0-9]+", value):
                raise ValueError("expected unsigned integer")
            result[field_name] = int(value)
        elif field_name in {"price", "rating", "lat", "lng"}:
            if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value):
                raise ValueError("expected decimal")
            result[field_name] = _json_number(value)
        elif field_name in {"is_open", "jain_friendly"}:
            if value not in {"False", "True"}:
                raise ValueError("expected boolean")
            result[field_name] = value == "True"
        elif field_name == "allergens":
            result[field_name] = value.split(";") if value else []
        else:
            result[field_name] = value
    return result


def _records[T: (RestaurantRow, DishRow, IntentRow)](
    root: Path, name: str, model: type[T], audit: Validation
) -> dict[str, T]:
    path = root / name
    indexed: dict[str, T] = {}
    is_csv = name.endswith(".csv")
    try:
        if path.is_symlink() or not path.is_file() or path.resolve().parent != root.resolve():
            audit.error(name, "missing_or_unsafe_file")
            return indexed
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            audit.error(name, "file_too_large")
            return indexed
        audit.files[name] = raw
        content = raw.decode("utf-8-sig")
        rows: list[Any]
        if is_csv:
            reader = csv.reader(io.StringIO(content, newline=""), strict=True)
            header = next(reader, [])
            if len(header) != len(set(header)) or set(header) != set(model.model_fields):
                audit.error(name, "invalid_header")
                return indexed
            rows = list(reader)
        else:
            rows = json.loads(
                content,
                object_pairs_hook=_unique_keys,
                parse_float=_json_number,
                parse_constant=_json_number,
            )
            if not isinstance(rows, list):
                raise ValueError("expected JSON array")
    except (OSError, ValueError, InvalidOperation, RecursionError, csv.Error):
        audit.error(name, "invalid_file")
        return indexed

    for position, record in enumerate(rows, 2 if is_csv else 1):
        try:
            if is_csv:
                record = _csv_record(dict(zip(header, record, strict=True)))
            parsed = model.model_validate(record)
        except ValidationError as exc:
            # Never echo input values, arbitrary keys or descriptions in diagnostics.
            fields = sorted(
                {
                    str(err["loc"][0])
                    for err in exc.errors(include_input=False)
                    if err["loc"] and err["loc"][0] in model.model_fields
                }
            )
            audit.error(name, "invalid_record", row=position, fields=fields)
            continue
        except (ValueError, InvalidOperation):
            audit.error(name, "invalid_csv_row", row=position)
            continue
        key = str(parsed.id)
        if key in indexed:
            audit.error(
                name, "duplicate_id", row=position, id=key, conflicting=indexed[key] != parsed
            )
        else:
            indexed[key] = parsed
    return indexed


def _coverage(name: str, actual: set[str], expected: set[str], audit: Validation) -> None:
    for code, ids in (("missing_ids", expected - actual), ("unexpected_ids", actual - expected)):
        if ids:
            audit.error(name, code, count=len(ids), ids=sorted(ids)[:20])


def _catalog[T: (RestaurantRow, DishRow)](
    root: Path, table: str, model: type[T], expected: set[str], audit: Validation
) -> dict[str, T]:
    canonical = _records(root, table + ".json", model, audit)
    mirror = _records(root, table + ".csv", model, audit)
    _coverage(table + ".json", set(canonical), expected, audit)
    _coverage(table + ".csv", set(mirror), expected, audit)
    for key in sorted(canonical.keys() & mirror.keys()):
        first, second = canonical[key], mirror[key]
        if first != second:
            fields = [k for k in model.model_fields if getattr(first, k) != getattr(second, k)]
            audit.error(table, "conflicting_record", id=key, fields=fields)
    return canonical


def validate(root: Path = DEFAULT_SOURCE) -> Validation:
    audit = Validation()
    audit.restaurants = _catalog(root, "restaurants", RestaurantRow, RESTAURANT_IDS, audit)
    audit.dishes = _catalog(root, "dishes", DishRow, DISH_IDS, audit)
    audit.intents = _records(root, "intents.json", IntentRow, audit)
    _coverage("intents.json", set(audit.intents), INTENT_IDS, audit)

    cities = Counter(r.city for r in audit.restaurants.values())
    if len(cities) != 6 or any(n != 20 for n in cities.values()):
        audit.error("restaurants", "city_distribution", cities=len(cities))
    sizes = Counter(d.restaurant_id for d in audit.dishes.values())
    for d in audit.dishes.values():
        if d.restaurant_id not in audit.restaurants:
            audit.error("dishes", "orphan_dish", id=d.id, restaurant_id=d.restaurant_id)
    for r in audit.restaurants.values():
        if sizes[r.id] != 25:
            audit.error("restaurants", "menu_size", id=r.id, count=sizes[r.id])
    for item in audit.intents.values():
        if item.profile.city not in cities:
            audit.error("intents.json", "unknown_city", id=item.id)

    # Diagnostic only. Every description is untrusted, including template matches.
    atypical = sorted(
        r.id
        for r in audit.restaurants.values()
        if r.description
        != f"{r.cuisine.replace('_', ' ').title()} favourites in {r.city}, cooked fresh."
    )
    names = Counter((d.restaurant_id, d.name) for d in audit.dishes.values())
    audit.warnings = {
        "description_outliers": atypical,
        "zero_spice": sum(d.spice_level == 0 for d in audit.dishes.values()),
        "repeated_menu_name_groups": sum(n > 1 for n in names.values()),
    }
    return audit
