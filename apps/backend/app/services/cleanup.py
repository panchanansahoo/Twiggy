"""TTL cleanup for expired rate windows, sessions, and unused evaluation accounts.

Never deletes regular accounts or any user with orders, confirmations, group state,
or tool audit history.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.commerce import Cart, CheckoutConfirmation, CheckoutRequest, Order
from app.models.conversation import Conversation, ToolCallLog
from app.models.group import GroupCheckoutRequest, GroupInvite, GroupMember, GroupOrder
from app.models.identity import AccountToken, Address, AuthSession, RateWindow, User
from app.services.lifecycle import database_time


@dataclass(frozen=True)
class CleanupCounts:
    rate_windows: int
    auth_sessions: int
    account_tokens: int
    eval_users: int
    deleted_eval_owners: tuple[UUID, ...] = ()


def _rowcount(result: object) -> int:
    count = getattr(result, "rowcount", 0)
    return int(count) if isinstance(count, int) and count > 0 else 0


async def cleanup_expired_state(
    db: AsyncSession,
    settings: Settings,
    *,
    now: datetime | None = None,
    batch_size: int = 200,
) -> CleanupCounts:
    instant = now or await database_time(db)
    cutoff = instant - timedelta(seconds=settings.eval_cleanup_retention_seconds)
    minute = int(instant.timestamp()) // 60

    rate_result = await db.execute(delete(RateWindow).where(RateWindow.window < minute - 1))

    stale_sessions = (
        await db.scalars(
            select(AuthSession.id)
            .where(
                or_(
                    (AuthSession.revoked_at.is_not(None)) & (AuthSession.revoked_at < cutoff),
                    AuthSession.expires_at < cutoff,
                )
            )
            .order_by(AuthSession.expires_at, AuthSession.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    ).all()
    deleted_sessions = 0
    if stale_sessions:
        session_result = await db.execute(
            delete(AuthSession).where(AuthSession.id.in_(stale_sessions))
        )
        deleted_sessions = _rowcount(session_result)

    stale_tokens = (
        await db.scalars(
            select(AccountToken.id)
            .where(
                or_(
                    (AccountToken.consumed_at.is_not(None)) & (AccountToken.consumed_at < cutoff),
                    AccountToken.expires_at < cutoff,
                )
            )
            .order_by(AccountToken.expires_at, AccountToken.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    ).all()
    deleted_tokens = 0
    if stale_tokens:
        token_result = await db.execute(
            delete(AccountToken).where(AccountToken.id.in_(stale_tokens))
        )
        deleted_tokens = _rowcount(token_result)

    candidate_users = (
        await db.scalars(
            select(User.id)
            .where(
                User.is_evaluation.is_(True),
                User.created_at < cutoff,
                ~exists(
                    select(1).where(
                        AuthSession.user_id == User.id,
                        AuthSession.revoked_at.is_(None),
                        AuthSession.expires_at > instant,
                    )
                ),
                ~exists(select(1).where(Order.user_id == User.id)),
                ~exists(select(1).where(CheckoutConfirmation.user_id == User.id)),
                ~exists(select(1).where(CheckoutRequest.user_id == User.id)),
                ~exists(select(1).where(Cart.user_id == User.id, Cart.status == "ordered")),
                ~exists(select(1).where(GroupOrder.host_user_id == User.id)),
                ~exists(select(1).where(GroupMember.user_id == User.id)),
                ~exists(select(1).where(GroupInvite.created_by == User.id)),
                ~exists(select(1).where(GroupCheckoutRequest.user_id == User.id)),
                ~exists(select(1).where(ToolCallLog.user_id == User.id)),
            )
            .order_by(User.created_at, User.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    ).all()

    deleted_users = 0
    if candidate_users:
        await db.execute(delete(Cart).where(Cart.user_id.in_(candidate_users)))
        await db.execute(delete(Conversation).where(Conversation.user_id.in_(candidate_users)))
        await db.execute(delete(Address).where(Address.user_id.in_(candidate_users)))
        user_result = await db.execute(delete(User).where(User.id.in_(candidate_users)))
        deleted_users = _rowcount(user_result)
        deleted_owners = tuple(candidate_users)
    else:
        deleted_owners = ()

    return CleanupCounts(
        rate_windows=_rowcount(rate_result),
        auth_sessions=deleted_sessions,
        account_tokens=deleted_tokens,
        eval_users=deleted_users,
        deleted_eval_owners=deleted_owners,
    )
