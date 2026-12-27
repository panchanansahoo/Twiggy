"""PostgreSQL publication. All SQL identifiers come from the application's metadata."""

from datetime import time
from hashlib import sha256
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, or_, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.preferences import DIETS, to_paise
from app.dataset.validation import Validation
from app.models import Base
from app.models.catalog import Dish, Restaurant, SourceFile

TABLES = Base.metadata.tables


async def _merge(
    session: AsyncSession, table_name: str, rows: list[dict[str, Any]], *keys: str
) -> None:
    """Avoid rewriting identical rows, including their IDs and timestamps."""
    if not rows:
        return
    table = TABLES[table_name]
    stmt = insert(table)
    changed = {k: stmt.excluded[k] for k in rows[0] if k not in keys}
    if changed and table_name != "source_files":
        stmt = stmt.on_conflict_do_update(
            index_elements=keys,
            set_=changed,
            where=or_(*(table.c[k].is_distinct_from(v) for k, v in changed.items())),
        )
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=keys)
    await session.execute(stmt, rows)


async def _ids(session: AsyncSession, name: str, key: str) -> dict[str, UUID]:
    table = TABLES[name]
    result = await session.execute(select(table.c[key], table.c.id))
    return {k: v for k, v in result}


async def _archive(session: AsyncSession, data: Validation) -> dict[str, UUID]:
    result = {}
    for name, raw in data.files.items():
        if name == "intents.json":
            continue
        digest = sha256(raw).hexdigest()
        await _merge(
            session,
            "source_files",
            [{"filename": name, "sha256": digest, "content": raw}],
            "filename",
            "sha256",
        )
        result[name] = (
            await session.execute(
                select(SourceFile.id).where(
                    SourceFile.filename == name, SourceFile.sha256 == digest
                )
            )
        ).scalar_one()
    return result


async def _restaurants(session: AsyncSession, data: Validation, file_id: UUID) -> dict[str, UUID]:
    records = data.restaurants.values()
    await _merge(
        session, "cities", [{"name": k} for k in sorted({r.city for r in records})], "name"
    )
    await _merge(
        session,
        "cuisines",
        [
            {"code": k, "name": k.replace("_", " ").title()}
            for k in sorted({r.cuisine for r in records})
        ],
        "code",
    )
    cities = await _ids(session, "cities", "name")
    cuisines = await _ids(session, "cuisines", "code")
    rows = []
    for r in records:
        start, end = r.open_hours.split("-")
        rows.append(
            {
                "source_id": r.id,
                "source_file_id": file_id,
                "name": r.name,
                "city_id": cities[r.city],
                "cuisine_id": cuisines[r.cuisine],
                "description": r.description,
                "lat": r.lat,
                "lng": r.lng,
                "rating": r.rating,
                "opens_at": time.fromisoformat(start),
                "closes_at": time.fromisoformat(end),
                "is_open": r.is_open,
                "price_band": r.price_band,
            }
        )
    await _merge(session, "restaurants", rows, "source_id")
    return await _ids(session, "restaurants", "source_id")


async def _dishes(
    session: AsyncSession, data: Validation, file_id: UUID, restaurants: dict[str, UUID]
) -> None:
    records = data.dishes.values()
    tags = sorted({tag for d in records for tag in d.allergens})
    await _merge(session, "allergens", [{"code": k} for k in tags], "code")
    allergens = await _ids(session, "allergens", "code")
    await _merge(
        session,
        "dishes",
        [
            {
                "source_id": d.id,
                "source_file_id": file_id,
                "restaurant_id": restaurants[d.restaurant_id],
                "name": d.name,
                "veg_type": d.veg_type,
                "declared_allergen_count": len(d.allergens),
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "price_paise": to_paise(d.price),
                "prep_minutes": d.prep_minutes,
                "rating": d.rating,
            }
            for d in records
        ],
        "source_id",
    )
    dishes = await _ids(session, "dishes", "source_id")

    # Reconcile just the imported IDs. A tag removed upstream must not linger on reseed.
    links = TABLES["dish_allergens"]
    expected = {(dishes[d.id], allergens[tag]) for d in records for tag in d.allergens}
    actual = {
        (dish_id, tag_id)
        for dish_id, tag_id in await session.execute(
            select(links.c.dish_id, links.c.allergen_id)
            .join(Dish, Dish.id == links.c.dish_id)
            .where(Dish.source_id.in_(data.dishes.keys()))
        )
    }
    if obsolete := actual - expected:
        await session.execute(
            delete(links).where(tuple_(links.c.dish_id, links.c.allergen_id).in_(sorted(obsolete)))
        )
    await _merge(
        session,
        "dish_allergens",
        [
            {"dish_id": dish_id, "allergen_id": tag_id}
            for dish_id, tag_id in sorted(expected - actual)
        ],
        "dish_id",
        "allergen_id",
    )


async def seed(session: AsyncSession, data: Validation) -> None:
    if data.errors or not data.dishes or not data.restaurants:
        raise ValueError("dataset validation failed")
    async with session.begin():
        # Serialize publishers, including the read/diff/write of allergen links.
        await session.execute(text("LOCK TABLE source_files IN SHARE ROW EXCLUSIVE MODE"))
        files = await _archive(session, data)
        await _merge(session, "diets", [{"code": k} for k in DIETS], "code")
        restaurants = await _restaurants(session, data, files["restaurants.json"])
        await _dishes(session, data, files["dishes.json"], restaurants)


async def statistics(session: AsyncSession) -> dict[str, int]:
    names = (
        "cities",
        "cuisines",
        "restaurants",
        "dishes",
        "allergens",
        "dish_allergens",
        "diets",
        "source_files",
    )
    counts = [select(func.count()).select_from(TABLES[k]).scalar_subquery().label(k) for k in names]
    orphan_count = (
        select(func.count())
        .select_from(Dish)
        .outerjoin(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.id.is_(None))
        .scalar_subquery()
    )
    result = await session.execute(
        select(
            *counts,
            orphan_count.label("orphan_dishes"),
            func.min(Dish.price_paise).label("min_price_paise"),
            func.max(Dish.price_paise).label("max_price_paise"),
        )
    )
    return {str(k): int(v) for k, v in result.mappings().one().items() if v is not None}


async def reset_development(session: AsyncSession, settings: Settings, confirm: str) -> None:
    target = settings.database_url
    if (
        settings.app_env != "development"
        or target.host not in {"localhost", "127.0.0.1", "::1", "postgres"}
        or target.database != confirm
    ):
        raise ValueError("reset requires local development and the exact database name")
    async with session.begin():
        if await session.scalar(select(func.current_database())) != confirm:
            raise ValueError("connected database differs from confirmation")
        # No CASCADE. Exclude migration metadata and fail on unexpected external dependencies.
        names = ", ".join(f'"{name}"' for name in sorted(TABLES))
        await session.execute(text("TRUNCATE TABLE " + names))
