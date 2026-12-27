"""Transactional collaborative group ordering sharing existing policies and orders."""

import base64
import hmac
import json
import secrets
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal, cast
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.preferences import rupees, to_paise
from app.core.security import digest
from app.guardrails.availability import is_open
from app.guardrails.budget import HIGH_VALUE_PAISE, amounts
from app.guardrails.diet import strictest
from app.guardrails.errors import Code, Denied
from app.guardrails.policies import food_policy
from app.models.catalog import Allergen, City, Dish, DishAllergen, Restaurant
from app.models.commerce import Cart, CartItem, CheckoutConfirmation, Order, OrderItem
from app.models.group import (
    GroupCartItem,
    GroupCheckoutRequest,
    GroupInvite,
    GroupMember,
    GroupOrder,
)
from app.models.identity import Address, UserProfile
from app.repositories.discovery import Customer, Item, read_customers
from app.schemas.cart import CartRestaurant
from app.schemas.groups import (
    GroupCreate,
    GroupInviteCreated,
    GroupInviteView,
    GroupItemAdd,
    GroupItemUpdate,
    GroupItemView,
    GroupMemberView,
    GroupPreview,
    GroupRestaurantSelect,
    GroupSummary,
    GroupUpdate,
    GroupView,
    InviteCreate,
    SharedSafetyView,
)
from app.schemas.orders import Challenge, Declined, Destination, PlaceResult, Receipt, Venue
from app.services.auth import Principal
from app.services.delivery import estimate_travel

MAX_HOSTED_ACTIVE_GROUPS = 50
MAX_ACTIVE_GROUP_INVITES = 20


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _invalidate_confirmation(group: GroupOrder) -> None:
    group.confirmation_token_digest = None
    group.confirmation_terms_digest = None
    group.confirmation_snapshot = None
    group.confirmation_created_at = None
    group.confirmation_expires_at = None
    group.confirmed_at = None
    group.challenge_digest = None
    group.challenge_expires_at = None
    group.additional_confirmed_at = None


def _check_version(group: GroupOrder, expected: int | None) -> None:
    if expected is not None and group.version != expected:
        raise Denied(Code.CART_VERSION_CONFLICT)


def _require_open(group: GroupOrder) -> None:
    if group.status == "locked":
        raise Denied(Code.GROUP_LOCKED)
    if group.status in ("ordered", "closed"):
        raise Denied(Code.GROUP_CLOSED)


def _require_host(member: GroupMember) -> None:
    if member.role != "host":
        raise Denied(Code.HOST_REQUIRED)


async def _load_locked(
    db: AsyncSession, group_id: UUID, user_id: UUID, *, for_update: bool = True
) -> tuple[GroupOrder, GroupMember, list[GroupMember]]:
    stmt = select(GroupOrder).where(GroupOrder.id == group_id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    group = await db.scalar(stmt)
    if group is None:
        raise Denied(Code.NOT_FOUND)
    member_stmt = (
        select(GroupMember)
        .where(GroupMember.group_id == group_id, GroupMember.status == "active")
        .order_by(GroupMember.created_at, GroupMember.id)
    )
    if for_update:
        member_stmt = member_stmt.with_for_update().execution_options(populate_existing=True)
    members = list((await db.scalars(member_stmt)).all())
    me = next((m for m in members if m.user_id == user_id), None)
    if me is None:
        raise Denied(Code.NOT_FOUND)
    return group, me, members


async def _load_customers(
    db: AsyncSession, user_ids: list[UUID], *, for_update: bool = False
) -> dict[UUID, Customer]:
    if not user_ids:
        return {}
    ordered = sorted(set(user_ids), key=str)
    if for_update:
        # Lock profiles in deterministic order to avoid deadlocks.
        await db.scalars(
            select(UserProfile)
            .where(UserProfile.user_id.in_(ordered))
            .order_by(UserProfile.user_id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    return await read_customers(db, ordered)


async def _load_catalog(
    db: AsyncSession,
    dish_ids: set[UUID],
    venue_id: UUID | None,
    *,
    instant: datetime,
    lock: bool = False,
) -> tuple[dict[UUID, Item], Restaurant | None, bool | None]:
    if not dish_ids and venue_id is None:
        return {}, None, None
    if lock:
        await db.execute(text("LOCK TABLE source_files IN SHARE MODE"))
    venue: Restaurant | None = None
    venue_open: bool | None = None
    if venue_id is not None:
        if lock:
            vstmt = (
                select(Restaurant)
                .where(Restaurant.id == venue_id)
                .with_for_update(read=True)
                .execution_options(populate_existing=True)
            )
            venue = await db.scalar(vstmt)
        else:
            opened = func.twiggy_is_open(
                Restaurant.is_open,
                Restaurant.opens_at,
                Restaurant.closes_at,
                City.timezone,
                instant,
            )
            vrow = (
                await db.execute(
                    select(Restaurant, opened)
                    .join(City, City.id == Restaurant.city_id)
                    .where(Restaurant.id == venue_id)
                )
            ).first()
            if vrow is not None:
                venue, is_active = vrow
                venue_open = bool(is_active)
    if not dish_ids:
        return {}, venue, venue_open
    if not lock:
        allergen_subq = func.array(
            select(Allergen.code)
            .select_from(DishAllergen)
            .join(Allergen, Allergen.id == DishAllergen.allergen_id)
            .where(DishAllergen.dish_id == Dish.id)
            .scalar_subquery()
        )
        drows = (
            await db.execute(
                select(Dish, allergen_subq).where(Dish.id.in_(dish_ids)).order_by(Dish.id)
            )
        ).all()
        return {d.id: Item(d, frozenset(codes or ())) for d, codes in drows}, venue, venue_open
    dstmt = (
        select(Dish)
        .where(Dish.id.in_(dish_ids))
        .order_by(Dish.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    dishes = list((await db.scalars(dstmt)).all())
    tags: dict[UUID, set[str]] = {d.id: set() for d in dishes}
    astmt = (
        select(DishAllergen.dish_id, Allergen.code)
        .join(Allergen)
        .where(DishAllergen.dish_id.in_(tags.keys()))
        .with_for_update(read=True)
    )
    for did, tag in await db.execute(astmt):
        tags[did].add(tag)
    return {d.id: Item(d, frozenset(tags[d.id])) for d in dishes}, venue, venue_open


async def _evaluate(
    db: AsyncSession,
    config: Settings,
    group: GroupOrder,
    me: GroupMember,
    members: list[GroupMember],
    *,
    instant: datetime,
    lock: bool = False,
    override_items: list[GroupCartItem] | None = None,
) -> tuple[GroupView, str, Restaurant | None, dict[UUID, Item], list[GroupCartItem]]:
    items = override_items
    if items is None:
        istmt = (
            select(GroupCartItem)
            .where(GroupCartItem.group_id == group.id)
            .order_by(GroupCartItem.created_at, GroupCartItem.id)
        )
        if lock:
            istmt = istmt.with_for_update().execution_options(populate_existing=True)
        items = list((await db.scalars(istmt)).all())
    customers = await _load_customers(db, [m.user_id for m in members], for_update=lock)
    dish_ids = {line.dish_id for line in items}
    catalog_items, venue, venue_open = await _load_catalog(
        db, dish_ids, group.restaurant_id, instant=instant, lock=lock
    )
    me_customer = customers.get(me.user_id)
    if me_customer is not None and me_customer.city.id == group.city_id:
        city_name = me_customer.city.name
    else:
        city_name = (await db.scalar(select(City.name).where(City.id == group.city_id))) or ""

    member_by_id = {m.id: m for m in members}
    subtotals: dict[UUID, int] = defaultdict(int)
    counts: dict[UUID, int] = defaultdict(int)
    issues: list[Code] = []
    item_views: list[GroupItemView] = []
    metadata: list[tuple[object, ...]] = []

    for line in items:
        catalog_item = catalog_items.get(line.dish_id)
        if catalog_item is None:
            issues.append(Code.SAFETY_INFORMATION_MISSING)
            continue
        owner_member = member_by_id.get(line.member_id)
        if owner_member is None:
            continue
        dish = catalog_item.dish
        owner_customer = customers[owner_member.user_id]
        problem = food_policy(
            owner_customer, catalog_item, group.shared_diet, group.shared_allergens
        )
        if problem:
            issues.append(problem)
        line_total = dish.price_paise * line.quantity
        subtotals[owner_member.id] += line_total
        counts[owner_member.id] += line.quantity
        metadata.append(
            (
                str(line.id),
                str(line.member_id),
                dish.source_id,
                line.quantity,
                dish.price_paise,
                dish.veg_type,
                dish.jain_friendly,
                dish.declared_allergen_count,
                sorted(catalog_item.allergens),
            )
        )
        item_views.append(
            GroupItemView(
                id=line.id,
                dish_id=dish.source_id,
                name=dish.name,
                quantity=line.quantity,
                unit_price_paise=dish.price_paise,
                line_total_paise=line_total,
                prep_minutes=dish.prep_minutes,
                allergens=sorted(catalog_item.allergens)
                if dish.declared_allergen_count == len(catalog_item.allergens)
                else None,
                owner_member_id=owner_member.id,
                owner_user_id=owner_member.user_id,
                owner_name=owner_member.display_name,
                is_mine=owner_member.user_id == me.user_id,
            )
        )

    # Check shared safety across EVERY active participant without claiming safety
    # unless every item passes every member's declared diet and allergen checks.
    all_safe = bool(items)
    member_views: list[GroupMemberView] = []
    for member in members:
        customer = customers[member.user_id]
        compatible = True
        for line in items:
            ci = catalog_items.get(line.dish_id)
            if ci is None or food_policy(customer, ci, group.shared_diet, group.shared_allergens):
                compatible = False
                break
        if not compatible:
            all_safe = False
        personal_sub = subtotals[member.id]
        if customer.budget_paise is not None and personal_sub > customer.budget_paise:
            issues.append(Code.BUDGET_EXCEEDED)
        member_views.append(
            GroupMemberView(
                member_id=member.id,
                user_id=member.user_id,
                display_name=member.display_name,
                role=cast(Literal["host", "participant"], member.role),
                is_me=member.user_id == me.user_id,
                item_count=counts[member.id],
                subtotal_paise=personal_sub,
                subtotal=rupees(personal_sub),
                all_items_compatible=compatible,
            )
        )

    eta = None
    if venue:
        if venue.city_id != group.city_id:
            issues.insert(0, Code.RESTAURANT_CONFLICT)
        elif not (venue_open if venue_open is not None else await is_open(db, venue, instant)):
            issues.insert(0, Code.RESTAURANT_CLOSED)
        else:
            host_customer = customers[group.host_user_id]
            travel = estimate_travel(
                venue.lat,
                venue.lng,
                host_customer.lat,
                host_customer.lng,
                config.travel_speed_kmh,
                road_factor=config.travel_road_factor,
                buffer_minutes=config.travel_buffer_minutes,
            )
            if travel is not None and item_views:
                eta = max(v.prep_minutes for v in item_views) + travel.minutes

    totals = amounts(
        ((v.unit_price_paise, v.quantity) for v in item_views), config.delivery_fee_paise
    )
    if group.order_budget_paise is not None and totals.total > group.order_budget_paise:
        issues.append(Code.BUDGET_EXCEEDED)

    safety = SharedSafetyView(
        verified_for_all_members=all_safe,
        note=(
            "All current items pass declared diet and allergen checks for every active "
            "participant. Cross-contact is unverified."
            if all_safe
            else "Items are validated for their owner and any shared group restrictions. "
            "Do not assume shared food is safe for everyone. Cross-contact is unverified."
        ),
        shared_diet=group.shared_diet,
        shared_allergens=list(group.shared_allergens),
    )

    invites: list[GroupInviteView] = []
    if me.role == "host":
        rows = (
            await db.scalars(
                select(GroupInvite)
                .where(GroupInvite.group_id == group.id)
                .order_by(GroupInvite.created_at.desc())
            )
        ).all()
        invites = [
            GroupInviteView(
                invite_id=inv.id,
                created_at=inv.created_at,
                expires_at=inv.expires_at,
                revoked_at=inv.revoked_at,
                max_uses=inv.max_uses,
                use_count=inv.use_count,
                active=(
                    inv.revoked_at is None
                    and inv.expires_at > instant
                    and (inv.max_uses is None or inv.use_count < inv.max_uses)
                    and group.status == "open"
                ),
            )
            for inv in rows
        ]

    has_conf = (
        group.confirmation_token_digest is not None
        and group.confirmation_expires_at is not None
        and group.confirmation_expires_at > instant
    )

    view = GroupView(
        group_id=group.id,
        title=group.title,
        city=city_name,
        status=cast(Literal["open", "locked", "ordered", "closed"], group.status),
        role=cast(Literal["host", "participant"], me.role),
        version=group.version,
        restaurant=CartRestaurant(id=venue.source_id, name=venue.name) if venue else None,
        members=member_views,
        items=item_views,
        subtotal_paise=totals.subtotal,
        fees_paise=totals.fees,
        total_paise=totals.total,
        subtotal=rupees(totals.subtotal),
        fees=rupees(totals.fees),
        total=rupees(totals.total),
        order_budget_paise=group.order_budget_paise,
        eta_minutes=eta,
        required_approvals=totals.approvals,
        shared_safety=safety,
        violations=list(dict.fromkeys(issues)),
        has_active_confirmation=has_conf,
        confirmation_expires_at=group.confirmation_expires_at if has_conf else None,
        placed_order_id=group.placed_order_id,
        locked_at=group.locked_at,
        closed_at=group.closed_at,
        invites=invites,
    )

    host_customer = customers[group.host_user_id]
    digest_payload = [
        str(group.id),
        group.version,
        str(group.restaurant_id),
        group.shared_diet,
        sorted(group.shared_allergens),
        group.order_budget_paise,
        str(host_customer.lat),
        str(host_customer.lng),
        [
            (
                str(m.id),
                m.user_id.hex,
                sorted(customers[m.user_id].allergens),
                customers[m.user_id].diet,
                customers[m.user_id].budget_paise,
            )
            for m in members
        ],
        metadata,
        totals.total,
        totals.fees,
    ]
    terms_digest = sha256(
        json.dumps(digest_payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return view, terms_digest, venue, catalog_items, items


async def create_group(
    db: AsyncSession, config: Settings, principal: Principal, data: GroupCreate
) -> GroupView:
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == principal.user_id))
    if profile is None:
        raise Denied(Code.NOT_FOUND)
    active_count = await db.scalar(
        select(func.count())
        .select_from(GroupOrder)
        .where(
            GroupOrder.host_user_id == principal.user_id,
            GroupOrder.status.in_(("open", "locked")),
        )
    )
    if (active_count or 0) >= MAX_HOSTED_ACTIVE_GROUPS:
        raise HTTPException(429)
    group = GroupOrder(
        id=uuid4(),
        host_user_id=principal.user_id,
        city_id=profile.city_id,
        title=data.title,
        status="open",
        version=1,
        shared_diet=data.shared_diet,
        shared_allergens=data.shared_allergens,
        order_budget_paise=to_paise(data.order_budget) if data.order_budget is not None else None,
    )
    db.add(group)
    await db.flush()
    host = GroupMember(
        id=uuid4(),
        group_id=group.id,
        user_id=principal.user_id,
        role="host",
        display_name=(profile.name or "Host")[:80],
        status="active",
    )
    db.add(host)
    await db.commit()
    view, _, _, _, _ = await _evaluate(db, config, group, host, [host], instant=_utc_now())
    return view


async def list_groups(
    db: AsyncSession, config: Settings, principal: Principal
) -> list[GroupSummary]:
    member_count_subq = (
        select(func.count())
        .select_from(GroupMember)
        .where(GroupMember.group_id == GroupOrder.id, GroupMember.status == "active")
        .correlate(GroupOrder)
        .scalar_subquery()
    )
    subtotal_subq = (
        select(func.coalesce(func.sum(Dish.price_paise * GroupCartItem.quantity), 0))
        .select_from(GroupCartItem)
        .join(Dish, Dish.id == GroupCartItem.dish_id)
        .where(GroupCartItem.group_id == GroupOrder.id)
        .correlate(GroupOrder)
        .scalar_subquery()
    )
    rows = (
        await db.execute(
            select(
                GroupOrder,
                GroupMember.role,
                Restaurant.source_id,
                Restaurant.name,
                member_count_subq,
                subtotal_subq,
            )
            .join(GroupMember, GroupMember.group_id == GroupOrder.id)
            .outerjoin(Restaurant, Restaurant.id == GroupOrder.restaurant_id)
            .where(
                GroupMember.user_id == principal.user_id,
                GroupMember.status == "active",
            )
            .order_by(GroupOrder.created_at.desc())
            .limit(50)
        )
    ).all()
    summaries: list[GroupSummary] = []
    for group, role, venue_id, venue_name, member_count, subtotal in rows:
        sub = int(subtotal or 0)
        total = sub + (config.delivery_fee_paise if sub else 0)
        summaries.append(
            GroupSummary(
                group_id=group.id,
                title=group.title,
                status=cast(Literal["open", "locked", "ordered", "closed"], group.status),
                role=cast(Literal["host", "participant"], role),
                version=group.version,
                restaurant=CartRestaurant(id=venue_id, name=venue_name) if venue_id else None,
                member_count=int(member_count or 0),
                total_paise=total,
                total=rupees(total),
                placed_order_id=group.placed_order_id,
                created_at=group.created_at,
            )
        )
    return summaries


async def get_group(
    db: AsyncSession, config: Settings, principal: Principal, group_id: UUID
) -> GroupView:
    group, me, members = await _load_locked(db, group_id, principal.user_id, for_update=False)
    view, _, _, _, _ = await _evaluate(db, config, group, me, members, instant=_utc_now())
    return view


async def update_group(
    db: AsyncSession,
    config: Settings,
    principal: Principal,
    group_id: UUID,
    data: GroupUpdate,
) -> GroupView:
    group, me, members = await _load_locked(db, group_id, principal.user_id)
    _require_host(me)
    _require_open(group)
    _check_version(group, data.expected_version)
    changed = False
    if data.title is not None and data.title != group.title:
        group.title = data.title
        changed = True
    if "shared_diet" in data.model_fields_set and data.shared_diet != group.shared_diet:
        if data.shared_diet is not None:
            next_diet = (
                strictest(group.shared_diet, data.shared_diet)
                if group.shared_diet
                else data.shared_diet
            )
            if next_diet != group.shared_diet:
                group.shared_diet = next_diet
                changed = True
    if (
        "shared_allergens" in data.model_fields_set
        and data.shared_allergens is not None
        and data.shared_allergens != group.shared_allergens
    ):
        group.shared_allergens = data.shared_allergens
        changed = True
    if "order_budget" in data.model_fields_set:
        new_cap = to_paise(data.order_budget) if data.order_budget is not None else None
        if new_cap != group.order_budget_paise:
            group.order_budget_paise = new_cap
            changed = True
    if changed:
        _invalidate_confirmation(group)
        group.version += 1
        await db.commit()
    view, _, _, _, _ = await _evaluate(db, config, group, me, members, instant=_utc_now())
    return view


async def select_restaurant(
    db: AsyncSession,
    config: Settings,
    principal: Principal,
    group_id: UUID,
    data: GroupRestaurantSelect,
) -> GroupView:
    group, me, members = await _load_locked(db, group_id, principal.user_id)
    _require_host(me)
    _require_open(group)
    _check_version(group, data.expected_version)
    venue = await db.scalar(select(Restaurant).where(Restaurant.source_id == data.restaurant_id))
    if venue is None:
        raise Denied(Code.NOT_FOUND)
    if venue.city_id != group.city_id:
        raise Denied(Code.CITY_MISMATCH)
    existing = (
        await db.scalars(select(GroupCartItem).where(GroupCartItem.group_id == group.id))
    ).all()
    if group.restaurant_id != venue.id and existing:
        if not data.clear_items:
            raise Denied(Code.RESTAURANT_CONFLICT)
        await db.execute(delete(GroupCartItem).where(GroupCartItem.group_id == group.id))
    if group.restaurant_id != venue.id or data.clear_items:
        group.restaurant_id = venue.id
        _invalidate_confirmation(group)
        group.version += 1
        await db.commit()
    view, _, _, _, _ = await _evaluate(db, config, group, me, members, instant=_utc_now())
    return view


async def create_invite(
    db: AsyncSession, principal: Principal, group_id: UUID, data: InviteCreate
) -> GroupInviteCreated:
    group, me, _ = await _load_locked(db, group_id, principal.user_id)
    _require_host(me)
    _require_open(group)
    now = _utc_now()
    active_invites = await db.scalar(
        select(func.count())
        .select_from(GroupInvite)
        .where(
            GroupInvite.group_id == group.id,
            GroupInvite.revoked_at.is_(None),
            GroupInvite.expires_at > now,
        )
    )
    if (active_invites or 0) >= MAX_ACTIVE_GROUP_INVITES:
        raise HTTPException(429)
    raw = secrets.token_urlsafe(32)
    inv = GroupInvite(
        id=uuid4(),
        created_at=now,
        group_id=group.id,
        created_by=principal.user_id,
        token_digest=digest(raw),
        expires_at=now + timedelta(seconds=data.expires_in_seconds),
        max_uses=data.max_uses,
        use_count=0,
    )
    db.add(inv)
    await db.commit()
    return GroupInviteCreated(
        invite_id=inv.id,
        created_at=inv.created_at,
        expires_at=inv.expires_at,
        revoked_at=None,
        max_uses=inv.max_uses,
        use_count=0,
        active=True,
        token=raw,
    )


async def revoke_invite(
    db: AsyncSession, config: Settings, principal: Principal, group_id: UUID, invite_id: UUID
) -> GroupView:
    group, me, members = await _load_locked(db, group_id, principal.user_id)
    _require_host(me)
    inv = await db.scalar(
        select(GroupInvite)
        .where(GroupInvite.id == invite_id, GroupInvite.group_id == group.id)
        .with_for_update()
    )
    if inv is None:
        raise Denied(Code.NOT_FOUND)
    if inv.revoked_at is None:
        inv.revoked_at = _utc_now()
        group.version += 1
        await db.commit()
    view, _, _, _, _ = await _evaluate(db, config, group, me, members, instant=_utc_now())
    return view


async def join_group(
    db: AsyncSession, config: Settings, principal: Principal, token: str
) -> GroupView:
    now = _utc_now()
    token_hash = digest(token.strip())
    inv = await db.scalar(
        select(GroupInvite)
        .where(GroupInvite.token_digest == token_hash)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if inv is None:
        raise Denied(Code.INVITE_INVALID)
    group = await db.scalar(
        select(GroupOrder)
        .where(GroupOrder.id == inv.group_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if group is None:
        raise Denied(Code.INVITE_INVALID)
    if inv.revoked_at is not None:
        raise Denied(Code.INVITE_REVOKED)
    _require_open(group)
    if now >= inv.expires_at:
        raise Denied(Code.INVITE_EXPIRED)
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == principal.user_id))
    if profile is None:
        raise Denied(Code.NOT_FOUND)
    if profile.city_id != group.city_id:
        raise Denied(Code.CITY_MISMATCH)
    existing = await db.scalar(
        select(GroupMember)
        .where(GroupMember.group_id == group.id, GroupMember.user_id == principal.user_id)
        .with_for_update()
    )
    if existing and existing.status == "active":
        members = list(
            (
                await db.scalars(
                    select(GroupMember).where(
                        GroupMember.group_id == group.id, GroupMember.status == "active"
                    )
                )
            ).all()
        )
        view, _, _, _, _ = await _evaluate(db, config, group, existing, members, instant=now)
        return view
    if inv.max_uses is not None and inv.use_count >= inv.max_uses:
        raise Denied(Code.INVITE_EXHAUSTED)
    if existing:
        if existing.removed_at is not None and inv.created_at <= existing.removed_at:
            raise Denied(Code.INVITE_REVOKED)
        existing.status = "active"
        existing.removed_at = None
        existing.display_name = (profile.name or "Participant")[:80]
        member = existing
    else:
        member = GroupMember(
            id=uuid4(),
            group_id=group.id,
            user_id=principal.user_id,
            role="participant",
            display_name=(profile.name or "Participant")[:80],
            status="active",
        )
        db.add(member)
    inv.use_count += 1
    _invalidate_confirmation(group)
    group.version += 1
    await db.commit()
    members = list(
        (
            await db.scalars(
                select(GroupMember)
                .where(GroupMember.group_id == group.id, GroupMember.status == "active")
                .order_by(GroupMember.created_at, GroupMember.id)
            )
        ).all()
    )
    view, _, _, _, _ = await _evaluate(db, config, group, member, members, instant=_utc_now())
    return view


async def remove_member(
    db: AsyncSession, config: Settings, principal: Principal, group_id: UUID, member_id: UUID
) -> GroupView:
    group, me, members = await _load_locked(db, group_id, principal.user_id)
    _require_host(me)
    if group.status in ("ordered", "closed"):
        raise Denied(Code.GROUP_CLOSED)
    target = next((m for m in members if m.id == member_id), None)
    if target is None:
        raise Denied(Code.NOT_FOUND)
    if target.role == "host":
        raise Denied(Code.INVALID_APPROVAL)
    target.status = "removed"
    target.removed_at = _utc_now()
    await db.execute(
        delete(GroupCartItem).where(
            GroupCartItem.group_id == group.id, GroupCartItem.member_id == target.id
        )
    )
    _invalidate_confirmation(group)
    group.version += 1
    await db.commit()
    remaining = [m for m in members if m.id != target.id]
    view, _, _, _, _ = await _evaluate(db, config, group, me, remaining, instant=_utc_now())
    return view


async def add_item(
    db: AsyncSession,
    config: Settings,
    principal: Principal,
    group_id: UUID,
    data: GroupItemAdd,
) -> GroupView:
    group, me, members = await _load_locked(db, group_id, principal.user_id)
    _require_open(group)
    _check_version(group, data.expected_version)
    now = _utc_now()
    await db.execute(text("LOCK TABLE source_files IN SHARE MODE"))
    dish = await db.scalar(
        select(Dish).where(Dish.source_id == data.dish_id).with_for_update(read=True)
    )
    if dish is None:
        raise Denied(Code.NOT_FOUND)
    if group.restaurant_id is None:
        raise Denied(Code.RESTAURANT_CONFLICT)
    if dish.restaurant_id != group.restaurant_id:
        raise Denied(Code.RESTAURANT_CONFLICT)
    venue = await db.scalar(
        select(Restaurant).where(Restaurant.id == dish.restaurant_id).with_for_update(read=True)
    )
    if venue is None or venue.city_id != group.city_id:
        raise Denied(Code.RESTAURANT_CONFLICT)
    if not await is_open(db, venue, now):
        raise Denied(Code.RESTAURANT_CLOSED)
    tags = frozenset(
        await db.scalars(
            select(Allergen.code)
            .join(DishAllergen)
            .where(DishAllergen.dish_id == dish.id)
            .with_for_update(read=True)
        )
    )
    item_record = Item(dish, tags)
    customers = await _load_customers(db, [m.user_id for m in members], for_update=True)
    owner_customer = customers[principal.user_id]
    violation = food_policy(owner_customer, item_record, group.shared_diet, group.shared_allergens)
    if violation:
        raise Denied(violation)
    existing_items = list(
        (
            await db.scalars(
                select(GroupCartItem).where(GroupCartItem.group_id == group.id).with_for_update()
            )
        ).all()
    )
    line = next(
        (row for row in existing_items if row.member_id == me.id and row.dish_id == dish.id),
        None,
    )
    new_qty = (line.quantity + data.quantity) if line else data.quantity
    if new_qty > 99:
        raise Denied(Code.INVALID_QUANTITY)
    # Check owner's personal budget against their personal subtotal.
    other_owner_sum = 0
    all_pairs: list[tuple[int, int]] = []
    other_dish_ids = {row.dish_id for row in existing_items if row.dish_id != dish.id}
    other_prices: dict[UUID, int] = {
        did: price
        for did, price in (
            await db.execute(
                select(Dish.id, Dish.price_paise)
                .where(Dish.id.in_(other_dish_ids))
                .with_for_update(read=True)
            )
        ).tuples()
    }
    for row in existing_items:
        if line and row.id == line.id:
            continue
        p = dish.price_paise if row.dish_id == dish.id else other_prices[row.dish_id]
        all_pairs.append((p, row.quantity))
        if row.member_id == me.id:
            other_owner_sum += p * row.quantity
    personal_total = other_owner_sum + dish.price_paise * new_qty
    if owner_customer.budget_paise is not None and personal_total > owner_customer.budget_paise:
        raise Denied(Code.BUDGET_EXCEEDED)
    all_pairs.append((dish.price_paise, new_qty))
    combined = amounts(all_pairs, config.delivery_fee_paise)
    if group.order_budget_paise is not None and combined.total > group.order_budget_paise:
        raise Denied(Code.BUDGET_EXCEEDED)
    if line:
        line.quantity = new_qty
    else:
        db.add(
            GroupCartItem(
                id=uuid4(),
                group_id=group.id,
                member_id=me.id,
                user_id=principal.user_id,
                restaurant_id=group.restaurant_id,
                dish_id=dish.id,
                quantity=new_qty,
            )
        )
    _invalidate_confirmation(group)
    group.version += 1
    await db.commit()
    view, _, _, _, _ = await _evaluate(db, config, group, me, members, instant=_utc_now())
    return view


async def update_item(
    db: AsyncSession,
    config: Settings,
    principal: Principal,
    group_id: UUID,
    item_id: UUID,
    data: GroupItemUpdate,
) -> GroupView:
    group, me, members = await _load_locked(db, group_id, principal.user_id)
    _require_open(group)
    _check_version(group, data.expected_version)
    line = await db.scalar(
        select(GroupCartItem)
        .where(GroupCartItem.id == item_id, GroupCartItem.group_id == group.id)
        .with_for_update()
    )
    if line is None:
        raise Denied(Code.NOT_FOUND)
    if line.user_id != principal.user_id:
        raise Denied(Code.ITEM_NOT_OWNED)
    await db.execute(text("LOCK TABLE source_files IN SHARE MODE"))
    dish = await db.scalar(select(Dish).where(Dish.id == line.dish_id).with_for_update(read=True))
    if dish is None:
        raise Denied(Code.SAFETY_INFORMATION_MISSING)
    venue = await db.scalar(
        select(Restaurant).where(Restaurant.id == dish.restaurant_id).with_for_update(read=True)
    )
    if venue is None or venue.city_id != group.city_id:
        raise Denied(Code.RESTAURANT_CONFLICT)
    if not await is_open(db, venue, _utc_now()):
        raise Denied(Code.RESTAURANT_CLOSED)
    customers = await _load_customers(db, [principal.user_id], for_update=True)
    owner_customer = customers[principal.user_id]
    tags = frozenset(
        await db.scalars(
            select(Allergen.code)
            .join(DishAllergen)
            .where(DishAllergen.dish_id == dish.id)
            .with_for_update(read=True)
        )
    )
    violation = food_policy(
        owner_customer, Item(dish, tags), group.shared_diet, group.shared_allergens
    )
    if violation:
        raise Denied(violation)
    existing_items = list(
        (
            await db.scalars(
                select(GroupCartItem).where(GroupCartItem.group_id == group.id).with_for_update()
            )
        ).all()
    )
    other_ids = {r.dish_id for r in existing_items if r.id != line.id}
    prices: dict[UUID, int] = {
        did: price
        for did, price in (
            await db.execute(
                select(Dish.id, Dish.price_paise)
                .where(Dish.id.in_(other_ids))
                .with_for_update(read=True)
            )
        ).tuples()
    }
    personal_total = dish.price_paise * data.quantity + sum(
        prices[r.dish_id] * r.quantity
        for r in existing_items
        if r.id != line.id and r.member_id == me.id
    )
    if owner_customer.budget_paise is not None and personal_total > owner_customer.budget_paise:
        raise Denied(Code.BUDGET_EXCEEDED)
    combined = amounts(
        [
            (dish.price_paise, data.quantity)
            if r.id == line.id
            else (prices[r.dish_id], r.quantity)
            for r in existing_items
        ],
        config.delivery_fee_paise,
    )
    if group.order_budget_paise is not None and combined.total > group.order_budget_paise:
        raise Denied(Code.BUDGET_EXCEEDED)
    line.quantity = data.quantity
    _invalidate_confirmation(group)
    group.version += 1
    await db.commit()
    view, _, _, _, _ = await _evaluate(db, config, group, me, members, instant=_utc_now())
    return view


async def remove_item(
    db: AsyncSession,
    config: Settings,
    principal: Principal,
    group_id: UUID,
    item_id: UUID,
    expected_version: int | None = None,
) -> GroupView:
    group, me, members = await _load_locked(db, group_id, principal.user_id)
    _require_open(group)
    _check_version(group, expected_version)
    line = await db.scalar(
        select(GroupCartItem)
        .where(GroupCartItem.id == item_id, GroupCartItem.group_id == group.id)
        .with_for_update()
    )
    if line is None:
        raise Denied(Code.NOT_FOUND)
    if line.user_id != principal.user_id:
        raise Denied(Code.ITEM_NOT_OWNED)
    await db.delete(line)
    _invalidate_confirmation(group)
    group.version += 1
    await db.commit()
    view, _, _, _, _ = await _evaluate(db, config, group, me, members, instant=_utc_now())
    return view


async def set_lock(
    db: AsyncSession,
    config: Settings,
    principal: Principal,
    group_id: UUID,
    *,
    locked: bool,
    expected_version: int | None = None,
) -> GroupView:
    group, me, members = await _load_locked(db, group_id, principal.user_id)
    _require_host(me)
    if group.status in ("ordered", "closed"):
        raise Denied(Code.GROUP_CLOSED)
    _check_version(group, expected_version)
    target_status = "locked" if locked else "open"
    if group.status != target_status:
        group.status = target_status
        group.locked_at = _utc_now() if locked else None
        _invalidate_confirmation(group)
        group.version += 1
        await db.commit()
    view, _, _, _, _ = await _evaluate(db, config, group, me, members, instant=_utc_now())
    return view


async def close_group(
    db: AsyncSession, config: Settings, principal: Principal, group_id: UUID
) -> GroupView:
    group, me, members = await _load_locked(db, group_id, principal.user_id)
    _require_host(me)
    now = _utc_now()
    if group.status not in ("ordered", "closed"):
        group.status = "closed"
        group.closed_at = now
        _invalidate_confirmation(group)
        group.version += 1
        # Revoke all active invitations when closing a group session.
        invites = (
            await db.scalars(
                select(GroupInvite).where(
                    GroupInvite.group_id == group.id, GroupInvite.revoked_at.is_(None)
                )
            )
        ).all()
        for inv in invites:
            inv.revoked_at = now
        await db.commit()
    view, _, _, _, _ = await _evaluate(db, config, group, me, members, instant=now)
    return view


async def _host_address(db: AsyncSession, host_id: UUID, city_id: UUID) -> Address:
    address = await db.scalar(
        select(Address)
        .where(
            Address.user_id == host_id,
            Address.city_id == city_id,
            Address.is_default,
        )
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if (
        address is None
        or address.lat is None
        or address.lng is None
        or not address.address_line.strip()
    ):
        raise Denied(Code.LOCATION_REQUIRED)
    return address


def _preview_warnings(view: GroupView) -> list[str]:
    warnings = [
        "Synthetic group order. No payment or delivery will take place.",
        view.shared_safety.note,
    ]
    if view.required_approvals == 2:
        warnings.append("Orders over ₹2,000 need a second approval.")
    return warnings


async def preview_group(
    db: AsyncSession,
    config: Settings,
    principal: Principal,
    group_id: UUID,
    expected_version: int | None = None,
) -> GroupPreview:
    group, me, members = await _load_locked(db, group_id, principal.user_id)
    _require_host(me)
    if group.status in ("ordered", "closed"):
        raise Denied(Code.GROUP_CLOSED)
    if group.status != "locked":
        raise Denied(Code.GROUP_NOT_LOCKED)
    _check_version(group, expected_version)
    now = _utc_now()
    view, terms_digest, venue, _, _ = await _evaluate(
        db, config, group, me, members, instant=now, lock=True
    )
    if not view.items or venue is None:
        raise Denied(Code.EMPTY_CART)
    if view.violations:
        raise Denied(view.violations[0])
    address = await _host_address(db, group.host_user_id, group.city_id)
    if view.eta_minutes is None:
        raise Denied(Code.LOCATION_REQUIRED)

    raw_token = secrets.token_urlsafe(32)
    expires_at = now + timedelta(seconds=config.confirmation_ttl_seconds)
    city_name = view.city
    warnings = _preview_warnings(view)
    snapshot = {
        "group_id": str(group.id),
        "group_version": group.version,
        "restaurant": {"id": venue.source_id, "name": venue.name},
        "items": [item.model_dump(mode="json") for item in view.items],
        "members": [m.model_dump(mode="json") for m in view.members],
        "subtotal_paise": view.subtotal_paise,
        "fees_paise": view.fees_paise,
        "total_paise": view.total_paise,
        "subtotal": str(view.subtotal),
        "fees": str(view.fees),
        "total": str(view.total),
        "delivery_address": Destination(
            id=address.id,
            address_line=address.address_line,
            city=city_name,
            lat=address.lat,
            lng=address.lng,
        ).model_dump(mode="json"),
        "eta_minutes": view.eta_minutes,
        "requires_additional_confirmation": view.required_approvals == 2,
        "shared_safety": view.shared_safety.model_dump(mode="json"),
        "warnings": warnings,
    }
    group.confirmation_token_digest = digest(raw_token)
    group.confirmation_terms_digest = terms_digest
    group.confirmation_snapshot = snapshot
    group.confirmation_created_at = now
    group.confirmation_expires_at = expires_at
    group.confirmed_at = None
    group.challenge_digest = None
    group.challenge_expires_at = None
    group.additional_confirmed_at = None
    await db.commit()
    return GroupPreview(
        group_id=group.id,
        group_version=group.version,
        restaurant=Venue(id=venue.source_id, name=venue.name),
        items=view.items,
        members=view.members,
        subtotal_paise=view.subtotal_paise,
        fees_paise=view.fees_paise,
        total_paise=view.total_paise,
        subtotal=view.subtotal,
        fees=view.fees,
        total=view.total,
        delivery_address=Destination.model_validate(snapshot["delivery_address"]),
        eta_minutes=view.eta_minutes,
        requires_additional_confirmation=view.required_approvals == 2,
        shared_safety=view.shared_safety,
        warnings=warnings,
        confirmation_id=raw_token,
        expires_at=expires_at,
        estimated_delivery_time=now + timedelta(minutes=view.eta_minutes),
    )


def _group_request_digest(
    confirmation_id: str,
    action: Literal["approve", "decline"],
    challenge_id: str | None,
    approved_total_paise: int | None,
) -> str:
    return digest(
        json.dumps(["group_place", action, confirmation_id, challenge_id, approved_total_paise])
    )


def _derive_group_challenge(
    config: Settings, group_id: UUID, user_id: UUID, nonce: UUID, key: str
) -> str:
    secret = config.jwt_secret.get_secret_value().encode()
    derived = hmac.digest(secret, b"twiggy-group-checkout/v1", "sha256")
    context = f"challenge:{group_id}:{user_id}:{nonce}:{key}".encode()
    return base64.urlsafe_b64encode(hmac.digest(derived, context, "sha256")).rstrip(b"=").decode()


def _record_group_request(
    db: AsyncSession,
    *,
    nonce: UUID,
    group_id: UUID,
    user_id: UUID,
    key: str | None,
    request_digest: str,
    outcome: Literal["challenge", "placed", "declined"],
    order_id: UUID | None = None,
) -> None:
    if key is not None:
        db.add(
            GroupCheckoutRequest(
                id=nonce,
                group_id=group_id,
                user_id=user_id,
                key_digest=digest(key),
                request_digest=request_digest,
                outcome=outcome,
                order_id=order_id,
            )
        )


async def place_group_order(
    db: AsyncSession,
    config: Settings,
    principal: Principal,
    group_id: UUID,
    confirmation_id: str,
    action: Literal["approve", "decline"],
    challenge_id: str | None = None,
    approved_total_paise: int | None = None,
    idempotency_key: str | None = None,
) -> PlaceResult:
    try:
        group, me, members = await _load_locked(db, group_id, principal.user_id)
        _require_host(me)
        req_digest = _group_request_digest(
            confirmation_id, action, challenge_id, approved_total_paise
        )
        req_nonce = uuid4()
        if idempotency_key is not None:
            previous = await db.scalar(
                select(GroupCheckoutRequest).where(
                    GroupCheckoutRequest.group_id == group.id,
                    GroupCheckoutRequest.user_id == principal.user_id,
                    GroupCheckoutRequest.key_digest == digest(idempotency_key),
                )
            )
            if previous is not None:
                if not hmac.compare_digest(previous.request_digest, req_digest):
                    raise Denied(Code.IDEMPOTENCY_CONFLICT)
                if previous.outcome == "declined":
                    return Declined()
                if previous.outcome == "placed" and previous.order_id is not None:
                    order = await db.scalar(
                        select(Order).where(
                            Order.id == previous.order_id,
                            Order.user_id == principal.user_id,
                        )
                    )
                    if order is None:
                        raise Denied(Code.NOT_FOUND)
                    raw_eta = (group.confirmation_snapshot or {}).get("eta_minutes")
                    eta_minutes = (
                        int(raw_eta)
                        if isinstance(raw_eta, (int, float)) and not isinstance(raw_eta, bool)
                        else 0
                    )
                    return Receipt(
                        order_id=order.id,
                        placed_at=order.created_at,
                        total=rupees(order.total_paise),
                        total_paise=order.total_paise,
                        estimated_delivery_time=order.created_at + timedelta(minutes=eta_minutes),
                    )
                if previous.outcome == "challenge":
                    now = _utc_now()
                    if (
                        group.status != "locked"
                        or not group.challenge_digest
                        or not group.challenge_expires_at
                    ):
                        raise Denied(Code.CONFIRMATION_STALE)
                    if now >= group.challenge_expires_at:
                        _invalidate_confirmation(group)
                        await db.commit()
                        raise Denied(Code.CHALLENGE_EXPIRED)
                    derived = _derive_group_challenge(
                        config, group.id, principal.user_id, previous.id, idempotency_key
                    )
                    if not hmac.compare_digest(group.challenge_digest, digest(derived)):
                        raise Denied(Code.INVALID_CHALLENGE)
                    raw_total = (group.confirmation_snapshot or {}).get("total_paise")
                    total_paise = raw_total if type(raw_total) is int else 0
                    return Challenge(
                        challenge_id=derived,
                        expires_at=group.challenge_expires_at,
                        total_paise=total_paise,
                    )
        if group.status == "ordered":
            raise Denied(Code.CONFIRMATION_REUSED)
        if group.status == "closed":
            raise Denied(Code.GROUP_CLOSED)
        if group.status != "locked":
            raise Denied(Code.GROUP_NOT_LOCKED)
        if (
            not group.confirmation_token_digest
            or not group.confirmation_expires_at
            or not group.confirmation_created_at
            or not group.confirmation_snapshot
            or not hmac.compare_digest(group.confirmation_token_digest, digest(confirmation_id))
        ):
            raise Denied(Code.INVALID_CONFIRMATION)
        now = _utc_now()
        if now >= group.confirmation_expires_at:
            _invalidate_confirmation(group)
            await db.commit()
            raise Denied(Code.CONFIRMATION_EXPIRED)
        if action == "decline":
            _invalidate_confirmation(group)
            group.version += 1
            _record_group_request(
                db,
                nonce=req_nonce,
                group_id=group.id,
                user_id=principal.user_id,
                key=idempotency_key,
                request_digest=req_digest,
                outcome="declined",
            )
            await db.commit()
            return Declined()

        view, terms_digest, venue, catalog_items, raw_items = await _evaluate(
            db, config, group, me, members, instant=now, lock=True
        )
        if (
            not raw_items
            or venue is None
            or view.violations
            or terms_digest != group.confirmation_terms_digest
        ):
            _invalidate_confirmation(group)
            await db.commit()
            raise Denied(view.violations[0] if view.violations else Code.CONFIRMATION_STALE)
        address = await _host_address(db, group.host_user_id, group.city_id)
        if (
            Destination(
                id=address.id,
                address_line=address.address_line,
                city=view.city,
                lat=address.lat,
                lng=address.lng,
            ).model_dump(mode="json")
            != group.confirmation_snapshot["delivery_address"]
        ):
            _invalidate_confirmation(group)
            await db.commit()
            raise Denied(Code.CONFIRMATION_STALE)

        now = _utc_now()
        if now >= group.confirmation_expires_at:
            _invalidate_confirmation(group)
            await db.commit()
            raise Denied(Code.CONFIRMATION_EXPIRED)

        needs_second = view.total_paise > HIGH_VALUE_PAISE
        if group.confirmed_at is None:
            if challenge_id is not None:
                raise Denied(Code.INVALID_CHALLENGE)
            group.confirmed_at = now
            if needs_second:
                raw_challenge = (
                    _derive_group_challenge(
                        config, group.id, principal.user_id, req_nonce, idempotency_key
                    )
                    if idempotency_key is not None
                    else secrets.token_urlsafe(32)
                )
                group.challenge_digest = digest(raw_challenge)
                group.challenge_expires_at = min(
                    group.confirmation_expires_at,
                    now + timedelta(seconds=config.challenge_ttl_seconds),
                )
                _record_group_request(
                    db,
                    nonce=req_nonce,
                    group_id=group.id,
                    user_id=principal.user_id,
                    key=idempotency_key,
                    request_digest=req_digest,
                    outcome="challenge",
                )
                await db.commit()
                return Challenge(
                    challenge_id=raw_challenge,
                    expires_at=group.challenge_expires_at,
                    total_paise=view.total_paise,
                )
        else:
            if not needs_second or not challenge_id:
                raise Denied(Code.ADDITIONAL_APPROVAL_REQUIRED)
            if (
                not group.challenge_digest
                or not group.challenge_expires_at
                or not hmac.compare_digest(group.challenge_digest, digest(challenge_id))
                or approved_total_paise != view.total_paise
                or now <= group.confirmed_at
            ):
                raise Denied(Code.INVALID_CHALLENGE)
            if now >= group.challenge_expires_at:
                _invalidate_confirmation(group)
                await db.commit()
                raise Denied(Code.CHALLENGE_EXPIRED)
            group.additional_confirmed_at = now

        # Create a genuine tracked Order via a dedicated ordered Cart + CheckoutConfirmation
        # so the host's active single-user cart is never touched or disturbed.
        group_cart = Cart(
            id=uuid4(),
            user_id=group.host_user_id,
            restaurant_id=venue.id,
            status="ordered",
            version=group.version,
            extra_diet=group.shared_diet,
            extra_allergens=list(group.shared_allergens),
            spend_limit_paise=group.order_budget_paise,
        )
        db.add(group_cart)
        await db.flush()
        aggregated: dict[UUID, int] = defaultdict(int)
        for line in raw_items:
            aggregated[line.dish_id] += line.quantity
        for dish_id, qty in aggregated.items():
            db.add(
                CartItem(
                    id=uuid4(),
                    cart_id=group_cart.id,
                    restaurant_id=venue.id,
                    dish_id=dish_id,
                    quantity=qty,
                )
            )
        await db.flush()
        confirmation = CheckoutConfirmation(
            id=uuid4(),
            created_at=group.confirmation_created_at,
            user_id=group.host_user_id,
            cart_id=group_cart.id,
            restaurant_id=venue.id,
            address_id=address.id,
            cart_version=group.version,
            total_paise=view.total_paise,
            terms_digest=terms_digest,
            token_digest=group.confirmation_token_digest,
            expires_at=group.confirmation_expires_at,
            confirmed_at=group.confirmed_at,
            additional_confirmed_at=group.additional_confirmed_at,
            consumed_at=now,
            challenge_digest=group.challenge_digest,
            challenge_expires_at=group.challenge_expires_at,
            snapshot=group.confirmation_snapshot,
        )
        # Clear digests on group_orders BEFORE inserting checkout_confirmations so
        # no duplicate token digest exists, and preserve clean terminal state.
        group.confirmation_token_digest = None
        group.challenge_digest = None
        group.challenge_expires_at = None
        db.add(confirmation)
        await db.flush()
        order = Order(
            id=uuid4(),
            user_id=group.host_user_id,
            restaurant_id=venue.id,
            confirmation_id=confirmation.id,
            total_paise=view.total_paise,
            created_at=now,
            status="placed",
            status_changed_at=now,
            next_transition_at=now + timedelta(seconds=config.order_placed_seconds),
            delivery_address_snapshot=json.dumps(group.confirmation_snapshot["delivery_address"]),
        )
        db.add(order)
        await db.flush()
        for dish_id, qty in aggregated.items():
            dish = catalog_items[dish_id].dish
            db.add(
                OrderItem(
                    id=uuid4(),
                    order_id=order.id,
                    restaurant_id=venue.id,
                    dish_id=dish.id,
                    dish_name=dish.name,
                    quantity=qty,
                    unit_price_paise=dish.price_paise,
                )
            )
        group.status = "ordered"
        group.placed_order_id = order.id
        group.version += 1
        # Revoke any lingering active invites.
        active_invites = (
            await db.scalars(
                select(GroupInvite).where(
                    GroupInvite.group_id == group.id, GroupInvite.revoked_at.is_(None)
                )
            )
        ).all()
        for inv in active_invites:
            inv.revoked_at = now
        _record_group_request(
            db,
            nonce=req_nonce,
            group_id=group.id,
            user_id=principal.user_id,
            key=idempotency_key,
            request_digest=req_digest,
            outcome="placed",
            order_id=order.id,
        )
        await db.commit()
        eta_minutes = view.eta_minutes or 0
        return Receipt(
            order_id=order.id,
            placed_at=order.created_at,
            total=view.total,
            total_paise=order.total_paise,
            estimated_delivery_time=order.created_at + timedelta(minutes=eta_minutes),
        )
    except IntegrityError as exc:
        await db.rollback()
        if (
            exc.orig
            and getattr(exc.orig.__cause__, "constraint_name", None)
            == "ck_orders_open_at_placement"
        ):
            raise Denied(Code.RESTAURANT_CLOSED) from exc
        raise
