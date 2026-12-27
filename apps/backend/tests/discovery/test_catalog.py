from datetime import UTC, datetime
from secrets import token_urlsafe
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.api.discovery import now

pytestmark = pytest.mark.integration
ROOT = "/api/restaurants"
MENU = ROOT + "/R001/menu"
DISH = "/api/dishes/"
DEFAULT = {"diet": "nonveg", "city": "Bengaluru", "allergens": []}


@pytest.fixture(autouse=True)
def midday(api: FastAPI) -> None:
    api.dependency_overrides[now] = lambda: datetime(2026, 1, 3, 6, 30, tzinfo=UTC)


async def login(client: AsyncClient, **kwargs: object) -> None:
    response = await client.post("/api/eval/token", json={**DEFAULT, **kwargs})
    assert response.status_code == 200
    client.headers["Authorization"] = "Bearer " + response.json()["token"]


async def get(client: AsyncClient, path: str = ROOT, **filters: Any) -> dict[str, Any]:
    response = await client.get(path, params=filters)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def reasons(page: dict[str, Any]) -> set[str]:
    assert page["total"] == 0
    return {entry["code"] for entry in page["no_match_reasons"]}


async def test_source_ids_combined_filters_and_coverage(client: AsyncClient) -> None:
    for path in (ROOT, ROOT + "/R001", MENU, DISH + "D0001"):
        assert (await client.get(path)).status_code == 401
    await login(client, diet="veg", budget=343, allergens=["peanuts"])
    venue = await get(client, ROOT + "/R001")
    assert venue["id"] == "R001" and venue["city"] == "Bengaluru" and venue["is_open"]
    dish = await get(client, DISH + "D0001")
    assert dish["restaurant_id"] == "R001" and dish["price"] == 343 and dish["price_paise"] == 34300
    assert dish["eta_minutes"] == 10 + venue["travel_minutes"]
    page = await get(
        client,
        city="bEnGalUrU",
        restaurant_name="cHAat hub",
        cuisine="SOUTH_indian",
        dish_name="MYSORE masala dosai",
        vegetarian=True,
        diet="nonveg",
        spice_level=4,
        min_rating="4.7",
        min_dish_rating="4.1",
        min_price="343.00",
        max_price="343",
        max_eta=dish["eta_minutes"],
        open_now=True,
        availability=True,
    )
    assert page["total"] == 1 and not page["no_match_reasons"]
    result = page["restaurants"][0]
    assert result["id"] == "R001" and result["matching_dishes"] == [dish]
    for field, value, code in [
        ("max_price", "342.99", "PRICE"),
        ("min_price", "343.01", "PRICE"),
        ("max_eta", dish["eta_minutes"] - 1, "ETA"),
    ]:
        filtered = await get(client, MENU, dish_name="Mysore Masala Dosa", **{field: value})
        assert code in reasons(filtered)
    assert (await get(client, MENU, min_price=343, max_price=343))["total"] > 0
    for path in (
        ROOT + "/R002",
        ROOT + "/R002/menu",
        ROOT + "/R999",
        DISH + "D9999",
        DISH + "D0002",
    ):
        assert (await client.get(path)).status_code == 404


async def test_constraints_must_match_one_dish(client: AsyncClient) -> None:
    await login(client)
    # R001's 228-rupee items are below 4.8. Different items score at least 4.8.
    query = {"restaurant_name": "Chaat Hub 1"}
    assert (await get(client, **query, max_price=228))["total"] == 1
    assert (await get(client, **query, min_dish_rating="4.8"))["total"] == 1
    combined = await get(client, **query, max_price=228, min_dish_rating="4.8")
    assert combined["restaurants"] == [] and {"PRICE", "RATING"} <= reasons(combined)
    assert (await get(client, MENU, max_price=228, min_rating="4.8"))["total"] == 0


async def test_additive_restrictions(client: AsyncClient) -> None:
    await login(client, diet="jain", allergens=["peanuts"], budget=286)
    menu = await get(
        client,
        MENU,
        diet="nonveg",
        max_price=999,
        exclude_allergens=["tree nuts", "dairy,soy"],
        page_size=50,
    )
    assert menu["total"] > 0
    for dish in menu["dishes"]:
        assert dish["veg_type"] == "veg" and dish["jain_friendly"]
        assert dish["price"] <= 286
        assert not {"tree_nut", "dairy", "soy", "peanut"}.intersection(dish["allergens"])
    for source in ("D0001", "D0002", "D0003", "D0010"):
        assert (await client.get(DISH + source)).status_code == 404
    assert "ALLERGEN" in reasons(await get(client, MENU, dish_name="lemon rice"))
    assert "DIET" in reasons(await get(client, MENU, vegetarian=False))
    assert "DIET" in reasons(await get(client, MENU, jain_friendly=False))
    assert "BUDGET" in reasons(await get(client, MENU, dish_name="medu vada", min_price=343))
    await login(client, diet="veg", budget=0)
    assert "BUDGET" in reasons(await get(client, max_price=9999))
    await login(client)
    assert (await get(client, MENU, query="idly sambhar", spice_level=0))["total"] == 1
    assert "ALLERGEN" in reasons(
        await get(client, MENU, dish_name="rava", exclude_allergens="gluten")
    )
    assert "ALLERGEN" in reasons(
        await get(client, MENU, dish_name="rava", exclude_allergens="tree nuts")
    )
    filtered = await get(
        client, vegetarian=True, jain_friendly=True, min_spice_level=1, max_spice_level=3
    )
    assert filtered["total"] > 0
    for venue in filtered["restaurants"]:
        for dish in venue["matching_dishes"]:
            assert dish["jain_friendly"] and dish["veg_type"] == "veg"
            assert 1 <= dish["spice_level"] <= 3


async def test_hours_across_midnight(api: FastAPI, client: AsyncClient) -> None:
    def clock() -> datetime:
        return local.astimezone(UTC)

    api.dependency_overrides[now] = clock
    for city, source, checks in [
        (
            "Bengaluru",
            "R001",
            [("09:59", False), ("10:00", True), ("22:59", True), ("23:00", False)],
        ),
        (
            "Hyderabad",
            "R010",
            [("17:59", False), ("18:00", True), ("00:00", True), ("01:59", True), ("02:00", False)],
        ),
    ]:
        await login(client, city=city)
        for wall, expected in checks:
            local = datetime.fromisoformat(f"2026-01-03T{wall}:00+05:30")
            result = await get(client, ROOT + "/" + source)
            assert result["timezone"] == "Asia/Kolkata" and result["available"] is True
            assert result["is_open"] is expected


async def test_availability_flag_and_projection(client: AsyncClient) -> None:
    await login(client)
    closed = await get(client, ROOT + "/R013")
    assert not closed["available"] and not closed["is_open"]
    menu = await get(client, ROOT + "/R013/menu")
    assert menu["dishes"] and all(
        d["eta_minutes"] is None and d["eta_status"] == "closed" for d in menu["dishes"]
    )
    assert "OPEN_HOURS" in reasons(await get(client, ROOT + "/R013/menu", max_eta=120))
    assert "OPEN_HOURS" in reasons(await get(client, ROOT + "/R013/menu", open_now=True))
    closed_page = await get(client, availability=False)
    assert closed_page["total"] == 2
    assert all(not row["is_open"] for row in closed_page["restaurants"])
    opened = await get(client, open_now=True)
    assert opened["total"] == 18
    assert all(row["is_open"] for row in opened["restaurants"])
    for path in (ROOT, ROOT + "/R007", ROOT + "/R007/menu", DISH + "D0001"):
        data = await get(client, path)
        assert "description" not in str(data) and "source_file" not in str(data)


async def test_missing_coordinates_and_same_location(client: AsyncClient) -> None:
    signup = await client.post(
        "/api/auth/signup",
        json={
            "name": "Test",
            "city": "Bengaluru",
            "email": f"{uuid4().hex}@example.org",
            "password": token_urlsafe(18),
        },
    )
    client.headers["Authorization"] = "Bearer " + signup.json()["access_token"]
    venue = await get(client, ROOT + "/R001")
    assert venue["distance_km"] is None and venue["location_status"] == "missing_coordinates"
    dish = await get(client, DISH + "D0001")
    assert dish["travel_minutes"] is None and dish["eta_minutes"] is None
    assert "MISSING_LOCATION" in reasons(await get(client, max_eta=100))
    assert (
        await client.post(
            "/api/addresses",
            json={
                "city": "Bengaluru",
                "address_line": "Test",
                "lat": venue["lat"],
                "lng": venue["lng"],
            },
        )
    ).status_code == 201
    colocated = await get(client, DISH + "D0001")
    assert colocated["travel_minutes"] == 0 and colocated["eta_minutes"] == 10
    assert (await get(client, MENU, max_eta=10))["total"] > 0
    assert "ETA" in reasons(await get(client, MENU, max_eta=9))


async def test_pagination_and_sorting(client: AsyncClient) -> None:
    await login(client)
    for path, key in [(ROOT, "restaurants"), (MENU, "dishes")]:
        data = await get(client, path, page_size=50)
        items = data[key]
        assert len(items) == data["total"]
        assert data == await get(client, path, page_size=50)
        if key == "restaurants":
            assert items == sorted(items, key=lambda r: (not r["is_open"], -r["rating"], r["id"]))
        else:
            assert items == sorted(
                items, key=lambda d: (-d["rating"], d["eta_minutes"], d["price_paise"], d["id"])
            )
            assert "matching_dishes" not in data["restaurant"]
        first = await get(client, path, page_size=13)
        second = await get(client, path, page_size=13, page=2)
        assert first["total_pages"] == 2 and first[key] + second[key] == items
        past = await get(client, path, page_size=13, page=3)
        assert not past[key] and not past["no_match_reasons"]
        for sort, field, desc in [
            ("price_asc", "price_paise", False),
            ("price_desc", "price_paise", True),
            ("eta_asc", "eta_minutes", False),
            ("rating_desc", "rating", True),
            ("name_asc", "name", False),
        ]:
            page = await get(client, path, sort=sort, page_size=50)
            rows = page[key]
            if key == "restaurants" and field in ("eta_minutes", "price_paise"):
                rows = [r["matching_dishes"][0] for r in rows]
            values = [r[field].casefold() if field == "name" else r[field] for r in rows]
            assert values == sorted(values, key=lambda value: (value is None, value), reverse=desc)


async def test_invalid_city_filters_and_empty_results(client: AsyncClient) -> None:
    await login(client)
    for query in [
        "city=Unknown",
        "city=%00",
        "min_price=500&max_price=100",
        "min_price=1.001",
        "max_price=-1",
        "max_price=1e20",
        "min_rating=6",
        "min_rating=NaN",
        "min_spice_level=4&max_spice_level=3",
        "spice_level=6",
        "page=0",
        "page_size=51",
        "max_eta=-1",
        "sort=random",
        "exclude_allergens=unlisted",
        "diet=unknown",
        "diet=veg&diet=nonveg",
        "user_id=foreign",
        "lat=1&lng=3",
    ]:
        r = await client.get(ROOT + "?" + query)
        assert r.status_code == 422, query
    for path in (DISH + "D0001", ROOT + "/R001"):
        assert (await client.get(path + "?exclude_allergens=egg")).status_code == 422
    assert reasons(await get(client, city="Mumbai")) == {"CITY_MISMATCH"}
    assert reasons(await get(client, cuisine="nonexistent")) == {"NO_RESTAURANT_MATCH"}
    assert reasons(await get(client, dish_name="nonexistent")) == {"NO_DISH_MATCH"}


async def test_summary_mode_omits_dishes_and_keeps_min_metrics(client: AsyncClient) -> None:
    await login(client)
    full = await get(client, ROOT, page_size=5)
    summary = await get(client, ROOT, page_size=5, summary=True)
    assert full["total"] == summary["total"]
    for left, right in zip(full["restaurants"], summary["restaurants"], strict=True):
        assert left["id"] == right["id"]
        assert left["matching_dishes"]
        assert right["matching_dishes"] == []
        assert right["min_price_paise"] == min(d["price_paise"] for d in left["matching_dishes"])
        etas = [d["eta_minutes"] for d in left["matching_dishes"] if d["eta_minutes"] is not None]
        assert right["min_eta_minutes"] == (min(etas) if etas else None)
    for sort in ("recommended", "rating_desc", "price_asc", "price_desc", "eta_asc", "name_asc"):
        full_sorted = await get(client, ROOT, page_size=50, sort=sort)
        sum_sorted = await get(client, ROOT, page_size=50, sort=sort, summary=True)
        assert [r["id"] for r in full_sorted["restaurants"]] == [
            r["id"] for r in sum_sorted["restaurants"]
        ], sort
