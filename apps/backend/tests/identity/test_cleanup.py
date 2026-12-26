"""Real PostgreSQL tests for TTL cleanup of expired eval accounts and sessions."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import Database
from app.models.catalog import City, Diet, Restaurant
from app.models.commerce import Cart, CheckoutConfirmation, Order
from app.models.conversation import Conversation, Message, ToolCallLog
from app.models.group import GroupMember, GroupOrder
from app.models.identity import Address, AuthSession, RateWindow, User, UserProfile
from app.services.cleanup import cleanup_expired_state
from tests.schedule import open_schedule

__all__ = ["open_schedule"]


async def _make_user(
    db: AsyncSession,
    city_id: object,
    diet_id: object,
    *,
    is_evaluation: bool,
    created_at: datetime,
    session_expires_at: datetime,
    revoked_at: datetime | None = None,
) -> User:
    user = User(
        id=uuid4(),
        created_at=created_at,
        is_evaluation=is_evaluation,
        email=None if is_evaluation else f"u-{uuid4().hex}@example.com",
        password_hash=None if is_evaluation else "$argon2id$v=19$m=65536,t=3,p=1$test$hash",
    )
    db.add(user)
    await db.flush()
    db.add(
        UserProfile(
            user_id=user.id,
            name="Test User",
            diet_id=diet_id,
            city_id=city_id,
        )
    )
    db.add(
        Address(
            id=uuid4(),
            user_id=user.id,
            city_id=city_id,
            address_line="1 Test Street",
            is_default=True,
        )
    )
    db.add(
        AuthSession(
            id=uuid4(),
            user_id=user.id,
            created_at=created_at - timedelta(minutes=30),
            expires_at=session_expires_at,
            revoked_at=revoked_at,
        )
    )
    await db.flush()
    return user


async def test_cleanup_prunes_only_stale_unreferenced_eval_accounts(api: FastAPI) -> None:
    database: Database = api.state.database
    settings: Settings = api.state.settings.model_copy(
        update={"eval_cleanup_retention_seconds": 3600}
    )
    now = datetime.now(UTC)
    old = now - timedelta(hours=3)
    recent = now - timedelta(minutes=10)
    future = now + timedelta(hours=1)
    minute = int(now.timestamp()) // 60

    async with database.sessions.begin() as db:
        city_id = await db.scalar(select(City.id).limit(1))
        diet_id = await db.scalar(select(Diet.id).where(Diet.code == "veg"))
        restaurant_id = await db.scalar(select(Restaurant.id).where(Restaurant.source_id == "R001"))
        assert city_id is not None and diet_id is not None and restaurant_id is not None

        db.add(RateWindow(key="stale-key", window=minute - 5, hits=1))
        db.add(RateWindow(key="fresh-key", window=minute, hits=2))

        stale_eval = await _make_user(
            db, city_id, diet_id, is_evaluation=True, created_at=old, session_expires_at=old
        )
        cart = Cart(user_id=stale_eval.id, status="active")
        db.add(cart)
        conv = Conversation(user_id=stale_eval.id)
        db.add(conv)
        await db.flush()
        db.add(Message(conversation_id=conv.id, sequence=1, role="user", content="hi"))

        recent_eval = await _make_user(
            db, city_id, diet_id, is_evaluation=True, created_at=recent, session_expires_at=recent
        )
        active_eval = await _make_user(
            db, city_id, diet_id, is_evaluation=True, created_at=old, session_expires_at=future
        )
        regular_old = await _make_user(
            db, city_id, diet_id, is_evaluation=False, created_at=old, session_expires_at=old
        )
        revoked_future = AuthSession(
            id=uuid4(),
            user_id=regular_old.id,
            created_at=old - timedelta(minutes=30),
            expires_at=future,
            revoked_at=old,
        )
        db.add(revoked_future)
        logged_eval = await _make_user(
            db, city_id, diet_id, is_evaluation=True, created_at=old, session_expires_at=old
        )
        db.add(
            ToolCallLog(
                user_id=logged_eval.id,
                request_id="req-1",
                tool_name="view_cart",
                outcome_code="OK",
                duration_ms=10,
            )
        )
        confirmed_only_eval = await _make_user(
            db, city_id, diet_id, is_evaluation=True, created_at=old, session_expires_at=old
        )
        c_addr_id = await db.scalar(
            select(Address.id).where(Address.user_id == confirmed_only_eval.id)
        )
        assert c_addr_id is not None
        c_cart = Cart(user_id=confirmed_only_eval.id, restaurant_id=restaurant_id, status="active")
        db.add(c_cart)
        await db.flush()
        db.add(
            CheckoutConfirmation(
                id=uuid4(),
                created_at=old,
                user_id=confirmed_only_eval.id,
                cart_id=c_cart.id,
                restaurant_id=restaurant_id,
                address_id=c_addr_id,
                cart_version=1,
                total_paise=10000,
                terms_digest="b" * 64,
                token_digest=uuid4().hex + uuid4().hex,
                expires_at=old + timedelta(minutes=5),
            )
        )
        group_eval = await _make_user(
            db, city_id, diet_id, is_evaluation=True, created_at=old, session_expires_at=old
        )
        grp = GroupOrder(id=uuid4(), host_user_id=group_eval.id, city_id=city_id, title="Keep me")
        db.add(grp)
        await db.flush()
        db.add(
            GroupMember(
                id=uuid4(),
                group_id=grp.id,
                user_id=group_eval.id,
                role="host",
                display_name="Host",
                status="active",
            )
        )
        ordered_eval = await _make_user(
            db, city_id, diet_id, is_evaluation=True, created_at=old, session_expires_at=old
        )
        addr_id = await db.scalar(select(Address.id).where(Address.user_id == ordered_eval.id))
        assert addr_id is not None
        o_cart = Cart(user_id=ordered_eval.id, restaurant_id=restaurant_id, status="ordered")
        db.add(o_cart)
        await db.flush()
        conf = CheckoutConfirmation(
            id=uuid4(),
            created_at=old,
            user_id=ordered_eval.id,
            cart_id=o_cart.id,
            restaurant_id=restaurant_id,
            address_id=addr_id,
            cart_version=1,
            total_paise=10000,
            terms_digest="a" * 64,
            token_digest=uuid4().hex + uuid4().hex,
            expires_at=old + timedelta(minutes=5),
            confirmed_at=old + timedelta(seconds=10),
            consumed_at=old + timedelta(seconds=20),
        )
        db.add(conf)
        await db.flush()
        db.add(
            Order(
                id=uuid4(),
                created_at=old + timedelta(seconds=20),
                user_id=ordered_eval.id,
                restaurant_id=restaurant_id,
                confirmation_id=conf.id,
                delivery_address_snapshot="{}",
                status_changed_at=old + timedelta(seconds=20),
                next_transition_at=old + timedelta(seconds=35),
                total_paise=10000,
                status="placed",
            )
        )

    async with database.sessions.begin() as db:
        counts = await cleanup_expired_state(db, settings, now=now)

    assert counts.rate_windows == 1
    assert counts.eval_users == 1
    assert counts.auth_sessions == 7

    async with database.sessions() as db:
        remaining_rates = set((await db.scalars(select(RateWindow.key))).all())
        assert remaining_rates == {"fresh-key"}
        remaining_users = set((await db.scalars(select(User.id))).all())
        assert stale_eval.id not in remaining_users
        assert {
            recent_eval.id,
            active_eval.id,
            regular_old.id,
            logged_eval.id,
            confirmed_only_eval.id,
            group_eval.id,
            ordered_eval.id,
        } <= remaining_users
        remaining_sessions = set((await db.scalars(select(AuthSession.user_id))).all())
        assert {recent_eval.id, active_eval.id} <= remaining_sessions
        assert revoked_future.id not in set((await db.scalars(select(AuthSession.id))).all())
        assert await db.scalar(select(Cart.id).where(Cart.user_id == stale_eval.id)) is None
        assert (
            await db.scalar(select(Conversation.id).where(Conversation.user_id == stale_eval.id))
            is None
        )
        assert await db.scalar(select(Message.id).where(Message.conversation_id == conv.id)) is None
        assert await db.scalar(select(Address.id).where(Address.user_id == stale_eval.id)) is None
        assert (
            await db.scalar(select(UserProfile.user_id).where(UserProfile.user_id == stale_eval.id))
            is None
        )
