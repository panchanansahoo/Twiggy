"""Evaluate the same database opening rule used by discovery and placement."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import City, Restaurant


async def is_open(db: AsyncSession, restaurant: Restaurant, instant: datetime) -> bool:
    statement = (
        select(
            func.twiggy_is_open(
                Restaurant.is_open,
                Restaurant.opens_at,
                Restaurant.closes_at,
                City.timezone,
                instant,
            )
        )
        .select_from(Restaurant)
        .join(City)
        .where(Restaurant.id == restaurant.id)
    )
    return (await db.scalar(statement)) is True
