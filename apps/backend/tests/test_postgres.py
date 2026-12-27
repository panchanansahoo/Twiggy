"""Run the actual migration and data pipeline in a private transactional schema."""

import csv
import json
import shutil
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.config import Settings
from app.dataset.store import reset_development, seed, statistics
from app.dataset.validation import DEFAULT_SOURCE, Validation, validate
from app.db.session import Database
from app.models import Base
from app.models.catalog import City, Dish, DishAllergen, Restaurant, SourceFile
from app.models.commerce import Cart, CartItem, CheckoutConfirmation, Order, OrderItem
from app.models.identity import Address, User
from tests.migrations import migrate

pytestmark = pytest.mark.integration


@pytest.fixture
async def isolated() -> AsyncIterator[AsyncConnection]:
    db = Database(Settings())
    try:
        async with db.engine.connect() as connection:
            schema = "test_twiggy_" + uuid4().hex
            async with connection.begin() as transaction:
                try:
                    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
                    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
                    assert await connection.scalar(select(func.current_schema())) == schema
                    await connection.run_sync(migrate)
                    yield connection
                finally:
                    await transaction.rollback()
    finally:
        await db.close()


@pytest.fixture
async def session(isolated: AsyncConnection) -> AsyncIterator[AsyncSession]:
    async with AsyncSession(isolated, join_transaction_mode="create_savepoint") as db:
        yield db


@pytest.fixture(scope="module")
def catalog() -> Validation:
    data = validate()
    assert not data.errors
    return data


async def test_upgrade_downgrade(isolated: AsyncConnection) -> None:
    tables = text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
    expected = set(Base.metadata.tables) | {"alembic_version"}
    assert set(await isolated.scalars(tables)) == expected
    await isolated.run_sync(migrate, down=True)
    assert list(await isolated.scalars(tables)) == ["alembic_version"]
    await isolated.run_sync(migrate)
    assert set(await isolated.scalars(tables)) == expected


async def test_repeat_seed(session: AsyncSession, catalog: Validation) -> None:
    snapshots = []
    for _ in range(2):
        await seed(session, catalog)
        async with session.begin():
            summary = await statistics(session)
            assert summary == {
                "restaurants": 120,
                "dishes": 3000,
                "cities": 6,
                "cuisines": 8,
                "allergens": 7,
                "dish_allergens": 3133,
                "diets": 4,
                "source_files": 4,
                "orphan_dishes": 0,
                "min_price_paise": 9200,
                "max_price_paise": 70600,
            }
            snapshots.append(
                set(
                    await session.execute(
                        select(
                            Dish.source_id,
                            Dish.id,
                            Restaurant.source_id,
                            Restaurant.id,
                            Dish.price_paise,
                        ).join(Restaurant, Dish.restaurant_id == Restaurant.id)
                    )
                )
            )
    assert snapshots[0] == snapshots[1]
    for sid, uid, rid, restaurant_uuid, price in snapshots[0]:
        assert isinstance(uid, UUID) and isinstance(restaurant_uuid, UUID)
        assert rid == catalog.dishes[sid].restaurant_id
        assert price == int(catalog.dishes[sid].price) * 100
    assert await session.scalar(select(User.id)) is None
    assert (
        await session.scalar(select(Restaurant.description).where(Restaurant.source_id == "R007"))
        == catalog.restaurants["R007"].description
    )
    archived = {
        name: raw
        for name, raw in await session.execute(select(SourceFile.filename, SourceFile.content))
    }
    assert archived == {k: v for k, v in catalog.files.items() if k != "intents.json"}


async def test_rollback_and_reconciliation(
    session: AsyncSession, catalog: Validation, tmp_path: Path
) -> None:
    await seed(session, catalog)
    root = shutil.copytree(DEFAULT_SOURCE, tmp_path / "changes")
    path = root / "dishes.json"
    items = json.loads(path.read_text(encoding="utf-8"))
    items[0]["price"] = 111
    items[0]["allergens"] = ["soy"]
    path.write_text(json.dumps(items), encoding="utf-8")
    invalid = validate(root)
    assert invalid.errors
    with pytest.raises(ValueError):
        await seed(session, invalid)
    mirror = root / "dishes.csv"
    with mirror.open(encoding="utf-8", newline="") as f:
        records = list(csv.reader(f))
    records[1][6:8] = ["soy", "111"]
    with mirror.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(records)
    changed = validate(root)
    assert not changed.errors

    # Fail after changed files have been archived but before dish publication can finish.
    async with session.begin():
        await session.execute(
            text("ALTER TABLE dishes ADD CONSTRAINT force_rollback CHECK (price_paise <> 11100)")
        )
    with pytest.raises(IntegrityError):
        await seed(session, changed)
    price = select(Dish.price_paise).where(Dish.source_id == "D0001")
    async with session.begin():
        assert await session.scalar(price) == 34300
        assert (await statistics(session))["source_files"] == 4
        await session.execute(text("ALTER TABLE dishes DROP CONSTRAINT force_rollback"))
    await seed(session, changed)
    links = select(DishAllergen).join(Dish).where(Dish.source_id == "D0001")
    async with session.begin():
        assert await session.scalar(price) == 11100
        assert await session.scalar(links) is not None
        assert (await statistics(session))["source_files"] == 6
    await seed(session, catalog)
    assert await session.scalar(price) == 34300
    assert await session.scalar(links) is None


async def _rejected(session: AsyncSession, statement: Any) -> None:
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.execute(statement)


async def test_cart_constraints(session: AsyncSession, catalog: Validation) -> None:
    await seed(session, catalog)
    owner = await session.scalar(insert(User).returning(User.id))
    restaurant = await session.scalar(select(Restaurant.id).limit(1))
    cart = insert(Cart).values(user_id=owner, restaurant_id=restaurant)
    cart_id = await session.scalar(cart.returning(Cart.id))
    await _rejected(session, cart)
    await session.execute(cart.values(status="abandoned"))
    await session.execute(update(Cart).where(Cart.id == cart_id).values(status="ordered"))
    await session.execute(cart)
    dish = await session.scalar(select(Dish.id).where(Dish.restaurant_id == restaurant))
    other = await session.scalar(select(Dish.id).where(Dish.restaurant_id != restaurant))
    item = insert(CartItem).values(cart_id=cart_id, restaurant_id=restaurant, dish_id=dish)
    for quantity in (0, -1):
        await _rejected(session, item.values(quantity=quantity))
    await _rejected(session, item.values(dish_id=other, quantity=1))
    await _rejected(session, item.values(dish_id=uuid4(), quantity=1))
    await session.execute(item.values(quantity=1))
    await _rejected(session, item.values(quantity=2))
    await _rejected(session, update(Dish).where(Dish.id == dish).values(price_paise=0))
    await _rejected(session, update(Dish).where(Dish.id == dish).values(restaurant_id=uuid4()))


async def test_order_snapshots(session: AsyncSession, catalog: Validation) -> None:
    await seed(session, catalog)
    owner = await session.scalar(insert(User).returning(User.id))
    other = await session.scalar(insert(User).returning(User.id))
    restaurant = (await session.scalars(select(Restaurant).limit(1))).one()
    dish = (
        await session.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id).limit(1))
    ).one()
    cart_id = await session.scalar(
        insert(Cart).values(user_id=owner, restaurant_id=restaurant.id).returning(Cart.id)
    )
    address_id = await session.scalar(
        insert(Address)
        .values(
            user_id=owner,
            city_id=restaurant.city_id,
            address_line="test",
            lat=restaurant.lat,
            lng=restaurant.lng,
        )
        .returning(Address.id)
    )
    now = datetime.now(UTC)
    confirmation = insert(CheckoutConfirmation).values(
        user_id=owner,
        restaurant_id=restaurant.id,
        address_id=address_id,
        cart_id=cart_id,
        cart_version=1,
        terms_digest="a" * 64,
        token_digest="b" * 64,
        expires_at=now + timedelta(minutes=5),
        confirmed_at=now,
        consumed_at=now,
        total_paise=dish.price_paise,
    )
    await _rejected(session, confirmation.values(user_id=other))
    await _rejected(session, confirmation.values(total_paise=200001))
    await _rejected(session, confirmation.values(confirmed_at=now + timedelta(minutes=6)))
    cid = await session.scalar(confirmation.returning(CheckoutConfirmation.id))
    order = insert(Order).values(
        user_id=owner,
        restaurant_id=restaurant.id,
        confirmation_id=cid,
        total_paise=dish.price_paise,
        delivery_address_snapshot="test",
    )
    # Place against database wall time so this fixture also works near midnight.
    local = await session.scalar(text("SELECT clock_timestamp() AT TIME ZONE 'Asia/Kolkata'"))
    assert local is not None
    hours = update(Restaurant).where(Restaurant.id == restaurant.id)
    start = (local - timedelta(hours=1)).time()
    end = (local + timedelta(hours=1)).time()
    await session.execute(hours.values(is_open=False, opens_at=start, closes_at=end))
    await _rejected(session, order)
    await session.execute(hours.values(is_open=True, opens_at=end, closes_at=start))
    await _rejected(session, order)
    await session.execute(hours.values(opens_at=start, closes_at=end))
    await _rejected(session, order.values(user_id=other))
    order_id = await session.scalar(order.returning(Order.id))
    await _rejected(session, order)
    item = insert(OrderItem).values(
        order_id=order_id,
        restaurant_id=restaurant.id,
        dish_id=dish.id,
        quantity=1,
        dish_name=dish.name,
        unit_price_paise=dish.price_paise,
    )
    await _rejected(session, item.values(quantity=0))
    await _rejected(session, item.values(unit_price_paise=-1))
    await session.execute(item)
    original = dish.price_paise
    await session.execute(update(Dish).where(Dish.id == dish.id).values(price_paise=original + 100))
    await _rejected(session, update(OrderItem).values(unit_price_paise=1))
    await _rejected(session, delete(OrderItem))
    snapshot = (await session.scalars(select(OrderItem))).one()
    assert snapshot.unit_price_paise == original
    assert snapshot.created_at.utcoffset() == timedelta(0)


async def test_development_reset(session: AsyncSession, catalog: Validation) -> None:
    await seed(session, catalog)
    settings = Settings().model_copy(
        update={"app_env": "development", "postgres_host": "127.0.0.1"}
    )
    for bad in (
        {"app_env": "production"},
        {"postgres_host": "remote.invalid"},
        {"postgres_url": SecretStr("postgresql://user:pass@remote.invalid/twiggy")},
    ):
        with pytest.raises(ValueError):
            await reset_development(session, settings.model_copy(update=bad), settings.postgres_db)
    with pytest.raises(ValueError):
        await reset_development(session, settings, "wrong")
    async with session.begin():
        assert (await statistics(session))["restaurants"] == 120
    await reset_development(session, settings, settings.postgres_db)
    assert (await statistics(session))["restaurants"] == 0
    assert await session.scalar(text("SELECT version_num FROM alembic_version")) == "0012"
    proconfig = await session.scalar(
        text("SELECT proconfig FROM pg_proc WHERE proname = 'reject_manual_history'")
    )
    assert proconfig and any(entry.startswith("search_path=") for entry in proconfig)


async def test_identity_constraints(session: AsyncSession) -> None:
    await _rejected(session, insert(User).values(is_evaluation=False))
    await _rejected(session, insert(User).values(is_evaluation=True, email="eval@example.org"))
    await _rejected(session, insert(User).values(is_evaluation=True, password_hash="invalid"))
    await _rejected(
        session,
        insert(User).values(
            is_evaluation=False, email="Upper@example.org", password_hash="invalid"
        ),
    )
    owner = await session.scalar(insert(User).returning(User.id))
    city = await session.scalar(insert(City).values(name="Test").returning(City.id))
    address = insert(Address).values(user_id=owner, city_id=city, address_line="A", is_default=True)
    await _rejected(session, address.values(lat=20))
    await session.execute(address)
    await _rejected(session, address)
    await session.execute(address.values(is_default=False))


async def test_opening_clock_uses_supplied_zone(session: AsyncSession) -> None:
    instant = datetime(2026, 1, 20, 6, 30, tzinfo=UTC)
    check = text("SELECT twiggy_is_open(true, TIME '10:00', TIME '23:00', :tz, :instant)")
    assert await session.scalar(check, {"tz": "Asia/Kolkata", "instant": instant}) is True
    assert await session.scalar(check, {"tz": "UTC", "instant": instant}) is False
