"""SQL projections over private delivered orders. No copied event stream or embeddings."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Cuisine, Dish, Restaurant
from app.models.commerce import Order, OrderItem
from app.models.memory import UserMemory
from app.schemas.preferences import (
    History,
    HistoryQuery,
    Meal,
    MemoryHint,
    PastOrder,
    PreferencePatch,
    Preferences,
    SpendingRange,
)
from app.schemas.tracking import PurchasedItem
from app.services.profiles import locked_profile
from app.services.tracking import list_orders

# All v1 restaurant cities use this zone. Use placement time, never delivery time.
BASE = """
WITH local_orders AS (
 SELECT o.*,
        extract(hour from o.created_at AT TIME ZONE 'Asia/Kolkata') AS hour,
        CASE WHEN extract(isodow from o.created_at AT TIME ZONE 'Asia/Kolkata') IN (6, 7)
             THEN 'weekend' ELSE 'weekday' END AS day_kind,
        exp(-ln(2) * GREATEST(0, extract(epoch from (now() - o.created_at)) / 86400.0) / 30.0)
          AS decay_weight
 FROM orders o JOIN user_profiles p ON o.user_id=p.user_id
 WHERE o.user_id=:owner AND o.status='delivered'
 AND (p.inference_since IS NULL OR o.created_at > p.inference_since)
 AND NOT EXISTS (SELECT 1 FROM group_orders g WHERE g.placed_order_id = o.id)
), classified AS (
 SELECT *, CASE WHEN hour BETWEEN 5 AND 10 THEN 'breakfast'
                WHEN hour BETWEEN 11 AND 16 THEN 'lunch'
                WHEN hour BETWEEN 17 AND 22 THEN 'dinner' ELSE 'late' END AS meal
 FROM local_orders
), eligible AS (
 SELECT * FROM classified WHERE CAST(:meal AS text) IS NULL OR meal=:meal
)
"""

SUMMARY = (
    BASE
    + """
, ordered_seq AS (
 SELECT id, row_number() OVER (ORDER BY created_at DESC, id DESC) AS rk FROM eligible
), total_seq AS (
 SELECT count(*) AS cnt FROM ordered_seq
), lines AS (
 SELECT e.id AS purchase, e.created_at, e.day_kind, e.decay_weight, i.quantity,
        d.source_id AS dish_id, d.name, d.spice_level,
        r.source_id AS restaurant_id, r.name AS restaurant, c.name AS cuisine
 FROM eligible e JOIN order_items i ON i.order_id=e.id JOIN dishes d ON d.id=i.dish_id
 JOIN restaurants r ON r.id=e.restaurant_id JOIN cuisines c ON c.id=r.cuisine_id
), dish_streaks AS (
 SELECT d.dish_id,
        COALESCE(
          (SELECT min(os.rk) - 1 FROM ordered_seq os
           WHERE NOT EXISTS (
             SELECT 1 FROM lines l2 WHERE l2.purchase=os.id AND l2.dish_id=d.dish_id
           )),
          (SELECT cnt FROM total_seq)
        )::int AS streak
 FROM (SELECT DISTINCT dish_id FROM lines) d
)
SELECT count(*) AS completed_orders,
 percentile_disc(0.25) WITHIN GROUP (ORDER BY total_paise) AS low,
 percentile_disc(0.75) WITHIN GROUP (ORDER BY total_paise) AS high,
 CASE WHEN extract(isodow from now() AT TIME ZONE 'Asia/Kolkata') IN (6, 7)
      THEN 'weekend' ELSE 'weekday' END AS current_day_kind,
 (SELECT spice_level FROM lines GROUP BY spice_level
  ORDER BY sum(quantity * decay_weight) DESC,max(created_at) DESC,spice_level LIMIT 1) AS spice,
 ARRAY(SELECT jsonb_build_object('dish_id',l.dish_id,'name',l.name,'units',sum(l.quantity),
       'orders',count(*),'recency_score',round(sum(l.decay_weight)::numeric,3),
       'streak',ds.streak)
       FROM lines l JOIN dish_streaks ds ON ds.dish_id=l.dish_id
       GROUP BY l.dish_id,l.name,ds.streak
       ORDER BY sum(l.decay_weight) DESC,count(*) DESC,sum(l.quantity) DESC,
                max(l.created_at) DESC,l.dish_id LIMIT 10) AS dishes,
 ARRAY(SELECT jsonb_build_object('dish_id',l.dish_id,'name',l.name,'units',sum(l.quantity),
       'orders',count(*),'recency_score',round(sum(l.decay_weight)::numeric,3),'streak',0)
       FROM lines l
       WHERE l.day_kind = CASE WHEN extract(isodow from now() AT TIME ZONE 'Asia/Kolkata') IN (6,7)
                               THEN 'weekend' ELSE 'weekday' END
       GROUP BY l.dish_id,l.name
       ORDER BY sum(l.decay_weight) DESC,count(*) DESC,l.dish_id LIMIT 5) AS meal_day_dishes,
 ARRAY(SELECT jsonb_build_object('restaurant_id',restaurant_id,'name',restaurant,
       'orders',count(distinct purchase),
       'recency_score',round(sum(decay_weight / NULLIF(line_cnt,0))::numeric,3))
       FROM (SELECT *, count(*) OVER (PARTITION BY purchase) AS line_cnt FROM lines) lv
       GROUP BY restaurant_id,restaurant
       ORDER BY sum(decay_weight / NULLIF(line_cnt,0)) DESC,count(distinct purchase) DESC,
                max(created_at) DESC,restaurant_id LIMIT 5) AS favorites,
 ARRAY(SELECT jsonb_build_object('cuisine',cuisine,'orders',count(distinct purchase),
       'recency_score',round(sum(decay_weight / NULLIF(line_cnt,0))::numeric,3))
       FROM (SELECT *, count(*) OVER (PARTITION BY purchase) AS line_cnt FROM lines) lc
       GROUP BY cuisine
       ORDER BY sum(decay_weight / NULLIF(line_cnt,0)) DESC,count(distinct purchase) DESC,
                max(created_at) DESC,cuisine LIMIT 5) AS cuisines,
 ARRAY(SELECT jsonb_build_object('meal',meal,'orders',count(*)) FROM eligible
       GROUP BY meal ORDER BY count(*) DESC,max(created_at) DESC,meal) AS meals
FROM eligible
"""
)

USUAL = (
    BASE
    + """
, bundles AS (
 SELECT e.id,e.created_at,e.meal,e.total_paise,e.restaurant_id,c.name AS cuisine,
        r.source_id AS venue,
        jsonb_object_agg(CAST(i.dish_id AS text),i.quantity) AS bundle,
        bool_and(d.spice_level=:spice) AS spice_match
 FROM eligible e JOIN order_items i ON i.order_id=e.id JOIN dishes d ON d.id=i.dish_id
 JOIN restaurants r ON r.id=e.restaurant_id JOIN cuisines c ON c.id=r.cuisine_id
 GROUP BY e.id,e.created_at,e.meal,e.total_paise,e.restaurant_id,c.name,r.source_id
), ranked AS (
 SELECT *,count(*) OVER (PARTITION BY restaurant_id,bundle) AS frequency,
        row_number() OVER (ORDER BY created_at DESC,id DESC) AS recency FROM bundles
)
SELECT * FROM ranked
WHERE (CAST(:cuisine AS text) IS NULL OR lower(cuisine)=lower(:cuisine))
AND (CAST(:spice AS integer) IS NULL OR spice_match)
AND (CAST(:favorite AS text) IS NULL OR venue=:favorite)
AND (NOT :latest OR recency=1)
ORDER BY frequency DESC,recency LIMIT 1
"""
)


async def preferences(db: AsyncSession, owner: UUID, meal: Meal | None = None) -> Preferences:
    profile = await locked_profile(db, owner)
    row = (await db.execute(text(SUMMARY), {"owner": owner, "meal": meal})).one()
    memory_rows = (
        await db.scalars(
            select(UserMemory)
            .where(UserMemory.user_id == owner)
            .order_by(
                UserMemory.pinned.desc(),
                UserMemory.confidence.desc(),
                UserMemory.last_seen_at.desc(),
            )
            .limit(50)
        )
    ).all()
    hints = [
        MemoryHint(
            category=m.category,
            polarity=m.polarity,
            canonical_key=m.canonical_key,
            display_text=m.display_text,
            meal=m.meal,
            source=m.source,
            pinned=m.pinned,
            confidence=round(float(m.confidence), 3),
        )
        for m in memory_rows
    ]
    explicit = PreferencePatch.model_validate(profile, from_attributes=True)
    return Preferences(
        explicit=explicit,
        completed_orders=row.completed_orders,
        preferred_cuisine=profile.preferred_cuisine
        or (row.cuisines[0]["cuisine"] if row.cuisines else None),
        preferred_restaurant=profile.preferred_restaurant
        or (row.favorites[0]["restaurant_id"] if row.favorites else None),
        preferred_spice_level=profile.preferred_spice_level
        if profile.preferred_spice_level is not None
        else row.spice,
        spending_range=SpendingRange(low_paise=row.low, high_paise=row.high)
        if row.completed_orders
        else None,
        frequent_dishes=row.dishes,
        favorite_restaurants=row.favorites,
        cuisines=row.cuisines,
        meals=row.meals,
        day_kind=row.current_day_kind,
        meal_day_dishes=row.meal_day_dishes,
        soft_memories=hints,
    )


async def save(db: AsyncSession, owner: UUID, data: PreferencePatch | None) -> Preferences:
    profile = await locked_profile(db, owner)
    if data is None:
        profile.inference_since = await db.scalar(select(func.clock_timestamp()))
    else:
        if "preferred_cuisine" in data.model_fields_set:
            cuisine = data.preferred_cuisine
            if cuisine is not None:
                cuisine = await db.scalar(
                    select(Cuisine.name).where(func.lower(Cuisine.name) == cuisine.strip().lower())
                )
                if not cuisine:
                    raise HTTPException(422)
            profile.preferred_cuisine = cuisine
        if "preferred_restaurant" in data.model_fields_set:
            venue = data.preferred_restaurant
            if venue and not await db.scalar(
                select(Restaurant.id).where(
                    Restaurant.source_id == venue, Restaurant.city_id == profile.city_id
                )
            ):
                raise HTTPException(422)
            profile.preferred_restaurant = venue
        if "preferred_spice_level" in data.model_fields_set:
            profile.preferred_spice_level = data.preferred_spice_level
    profile.version += 1
    await db.flush()
    result = await preferences(db, owner)
    await db.commit()
    return result


async def history(db: AsyncSession, owner: UUID, query: HistoryQuery) -> History:
    page = await list_orders(db, owner, query.page, query.limit)
    rows = {o.order_id: PastOrder(**o.model_dump(), items=[]) for o in page.orders}
    if rows:
        for line, source in await db.execute(
            select(OrderItem, Dish.source_id)
            .join(Dish, Dish.id == OrderItem.dish_id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(Order.user_id == owner, Order.id.in_(rows.keys()))
            .order_by(OrderItem.id)
        ):
            rows[line.order_id].items.append(
                PurchasedItem(
                    dish_id=source,
                    name=line.dish_name,
                    quantity=line.quantity,
                    unit_price_paise=line.unit_price_paise,
                    line_total_paise=line.quantity * line.unit_price_paise,
                )
            )
    return History(orders=list(rows.values()), page=page.page, limit=query.limit, total=page.total)
