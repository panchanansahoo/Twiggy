import csv
import json
import shutil
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any

import pytest

from app.core.preferences import allergen, to_paise
from app.dataset.schema import DishRow
from app.dataset.validation import DEFAULT_SOURCE, validate


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return shutil.copytree(DEFAULT_SOURCE, tmp_path / "input")


def test_full_catalog() -> None:
    result = validate()
    assert not result.errors
    assert result.report()["counts"] == {
        "restaurants": 120,
        "dishes": 3000,
        "cities": 6,
        "cuisines": 8,
        "allergens": 7,
        "dish_allergens": 3133,
        "intents": 40,
    }
    assert result.restaurants["R001"].cuisine == "south_indian"
    assert result.dishes["D0001"].restaurant_id == "R001"
    assert all(d.restaurant_id in result.restaurants for d in result.dishes.values())
    assert result.warnings["zero_spice"] == 430
    assert result.warnings["repeated_menu_name_groups"] == 739
    outliers = result.warnings["description_outliers"]
    assert isinstance(outliers, list) and len(outliers) == 8
    assert result.restaurants["R007"].description not in json.dumps(result.report())


def test_exact_money() -> None:
    with localcontext() as ctx:
        ctx.prec = 3
        assert to_paise(343) == 34300
        assert to_paise(Decimal("12345.67")) == 1234567
        assert to_paise(Decimal("0.01")) == 1
        assert to_paise(Decimal("0.00")) == 0
        assert to_paise(Decimal("92233720368547758.07")) == 2**63 - 1


@pytest.mark.parametrize(
    "amount",
    [
        Decimal("1.001"),
        Decimal("-1"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("92233720368547758.08"),
        True,
        1.2,
        "23",
    ],
)
def test_invalid_money(amount: Any) -> None:
    with pytest.raises((ValueError, TypeError)):
        to_paise(amount)


def test_aliases_and_diet_conflicts() -> None:
    assert allergen("  PeanutS ") == "peanut"
    assert allergen("Tree-nuts") == "tree_nut"
    raw = json.loads(
        (DEFAULT_SOURCE / "dishes.json").read_text(encoding="utf-8"), parse_float=Decimal
    )[0]
    invalid: list[dict[str, object]] = [
        {"jain_friendly": True, "veg_type": "egg"},
        {"price": 0},
        {"price": True},
        {"price": Decimal("1.001")},
        {"spice_level": 6},
        {"allergens": ["peanuts", "peanut"]},
        {"allergens": ["unsupported"]},
        {"allergens": None},
    ]
    for changes in invalid:
        with pytest.raises(ValueError):
            DishRow.model_validate({**raw, **changes})


def test_equivalent_csv_order_and_aliases(source: Path) -> None:
    path = source / "dishes.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        header, *rows = csv.reader(stream)
    for row in rows:
        row[6] = ";".join(reversed(row[6].replace("peanut", "Peanuts").split(";")))
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows([header, *reversed(rows)])
    venues = source / "restaurants.csv"
    venues.write_text(
        venues.read_text(encoding="utf-8").replace(",South Indian,", ", south-INDIAN ,"),
        encoding="utf-8",
    )
    assert not validate(source).errors


def test_corrupt_records_are_reported_together(source: Path) -> None:
    path = source / "dishes.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0]["restaurant_id"] = "R999"
    records[1]["name"] = "do not echo this input"
    records[2].pop("price")
    records[3]["allergens"] = ["peanut", "peanuts"]
    records.pop()
    records.append({**records[0], "price": 80})
    path.write_text(json.dumps(records), encoding="utf-8")
    result = validate(source)
    codes = {e["code"] for e in result.errors}
    assert {
        "missing_ids",
        "duplicate_id",
        "conflicting_record",
        "orphan_dish",
        "invalid_record",
        "menu_size",
    } <= codes
    assert any(e.get("conflicting") for e in result.errors)
    assert "do not echo" not in json.dumps(result.report())


def test_corrupt_csv(source: Path) -> None:
    path = source / "restaurants.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[1] = lines[1].replace(",True,", ",false,")
    lines.append(lines[2])
    lines[3] += ",extra"
    path.write_text("\n".join(lines), encoding="utf-8")
    result = validate(source)
    assert {"invalid_csv_row", "duplicate_id", "missing_ids"} <= {e["code"] for e in result.errors}


def test_unreadable_or_structurally_invalid_input(source: Path) -> None:
    (source / "restaurants.csv").write_text("id,id\n", encoding="utf-8")
    (source / "intents.json").write_text('[{"id":1,"id":2}]', encoding="utf-8")
    (source / "dishes.json").rename(source / "missing.json")
    result = validate(source)
    assert {"invalid_header", "invalid_file", "missing_or_unsafe_file"} <= {
        e["code"] for e in result.errors
    }
    assert result.report()["valid"] is False
