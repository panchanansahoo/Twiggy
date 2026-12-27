"""Catalog projections and filtering shared by search, menus and ID lookups."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.preferences import rupees
from app.guardrails.errors import Code
from app.guardrails.policies import food_policy
from app.repositories.discovery import (
    CatalogVenue,
    Customer,
    ItemLike,
    VenueLike,
    city_exists,
    read_catalog,
    search_customer,
)
from app.schemas.discovery import (
    DishView,
    MenuPage,
    Page,
    Reason,
    ReasonCode,
    Relaxation,
    RestaurantMatch,
    RestaurantPage,
    RestaurantView,
    SearchFilters,
    Sort,
)
from app.services.delivery import estimate_travel
from app.services.search_terms import matches


def venue_view(
    venue: VenueLike,
    user: Customer,
    speed: int,
    *,
    road_factor: float = 1.0,
    buffer_minutes: int = 0,
) -> RestaurantView:
    r = venue.restaurant
    travel = estimate_travel(
        r.lat,
        r.lng,
        user.lat,
        user.lng,
        speed,
        road_factor=road_factor,
        buffer_minutes=buffer_minutes,
    )
    return RestaurantView(
        id=r.source_id,
        name=r.name,
        city=user.city.name,
        cuisine=venue.cuisine,
        rating=float(r.rating),
        price_band=r.price_band,
        lat=r.lat,
        lng=r.lng,
        timezone=user.city.timezone,
        open_hours=f"{r.opens_at:%H:%M}-{r.closes_at:%H:%M}",
        available=r.is_open,
        is_open=venue.is_open,
        travel_minutes=travel.minutes if travel else None,
        distance_km=travel.distance_km if travel else None,
        location_status="known" if travel else "missing_coordinates",
    )


def dish_view(item: ItemLike, venue: RestaurantView) -> DishView:
    d = item.dish
    minutes = venue.travel_minutes
    eta = None if minutes is None or not venue.is_open else minutes + d.prep_minutes
    return DishView(
        id=d.source_id,
        restaurant_id=venue.id,
        name=d.name,
        veg_type=d.veg_type,
        jain_friendly=d.jain_friendly,
        spice_level=d.spice_level,
        rating=float(d.rating),
        allergens=sorted(item.allergens),
        price_paise=d.price_paise,
        price=rupees(d.price_paise),
        prep_minutes=d.prep_minutes,
        travel_minutes=minutes,
        eta_minutes=eta,
        eta_status="closed"
        if not venue.is_open
        else ("missing_coordinates" if minutes is None else "estimated"),
        location_status=venue.location_status,
        is_open=venue.is_open,
    )


def venue_rejection(venue: VenueLike, f: SearchFilters, menu: bool) -> ReasonCode | None:
    r = venue.restaurant
    if not matches(f.restaurant_name, r.name) or not matches(f.cuisine, venue.cuisine):
        return "NO_RESTAURANT_MATCH"
    if f.availability is not None and r.is_open != f.availability:
        return "AVAILABILITY"
    if (f.open_now is not None and venue.is_open != f.open_now) or (
        f.max_eta is not None and not venue.is_open
    ):
        return "OPEN_HOURS"
    if not menu and f.min_rating is not None and r.rating < f.min_rating:
        return "RATING"
    if not venue.items:
        return "EMPTY_MENU"
    return None


def rejection(
    item: ItemLike, venue: RestaurantView, user: Customer, f: SearchFilters, menu: bool
) -> ReasonCode | None:
    """One candidate must pass every check. The first failure is safe to summarize."""
    d = item.dish
    if not matches(f.dish_name, d.name) or not matches(f.query, venue.name, venue.cuisine, d.name):
        return "NO_DISH_MATCH"
    violation = food_policy(user, item, f.diet, f.exclude_allergens)
    if violation == Code.DISH_UNAVAILABLE:
        return "AVAILABILITY"
    if violation == Code.DIET_VIOLATION:
        return "DIET"
    if violation == Code.SAFETY_INFORMATION_MISSING:
        return "SAFETY_INFORMATION_MISSING"
    if violation:
        return "ALLERGEN"
    if (f.vegetarian is not None and (d.veg_type == "veg") != f.vegetarian) or (
        f.jain_friendly is not None and f.jain_friendly != d.jain_friendly
    ):
        return "DIET"
    if user.budget_paise is not None and d.price_paise > user.budget_paise:
        return "BUDGET"
    if (f.min_paise is not None and d.price_paise < f.min_paise) or (
        f.max_paise is not None and d.price_paise > f.max_paise
    ):
        return "PRICE"
    if (
        (f.spice_level is not None and d.spice_level != f.spice_level)
        or (f.min_spice_level is not None and d.spice_level < f.min_spice_level)
        or (f.max_spice_level is not None and d.spice_level > f.max_spice_level)
    ):
        return "SPICE"
    if (menu and f.min_rating is not None and d.rating < f.min_rating) or (
        f.min_dish_rating is not None and d.rating < f.min_dish_rating
    ):
        return "RATING"
    if f.max_eta is not None:
        if venue.travel_minutes is None:
            return "MISSING_LOCATION"
        if d.prep_minutes + venue.travel_minutes > f.max_eta:
            return "ETA"
    return None


def duration(d: DishView) -> tuple[bool, int]:
    return d.eta_minutes is None, d.eta_minutes or 0


def rank_dishes(dishes: list[DishView], sort: Sort) -> None:
    # A second stable sort keeps recommended order for equal explicit keys.
    dishes.sort(key=lambda d: (-d.rating, duration(d), d.price_paise, d.id))
    if sort == "eta_asc":
        dishes.sort(key=duration)
    elif sort in ("price_asc", "price_desc"):
        dishes.sort(key=lambda d: d.price_paise, reverse=sort == "price_desc")
    elif sort == "name_asc":
        dishes.sort(key=lambda d: d.name.casefold())


@dataclass(slots=True)
class _Candidate:
    view: RestaurantView
    items: list[ItemLike]
    min_price_paise: int
    max_price_paise: int
    min_eta_minutes: int | None


def _rank_candidates(candidates: list[_Candidate], sort: Sort) -> None:
    candidates.sort(key=lambda c: (not c.view.is_open, -c.view.rating, c.view.id))
    if sort == "rating_desc":
        candidates.sort(key=lambda c: -c.view.rating)
    elif sort == "eta_asc":
        candidates.sort(key=lambda c: (c.min_eta_minutes is None, c.min_eta_minutes or 0))
    elif sort == "price_asc":
        candidates.sort(key=lambda c: c.min_price_paise)
    elif sort == "price_desc":
        candidates.sort(key=lambda c: -c.max_price_paise)
    elif sort == "name_asc":
        candidates.sort(key=lambda c: c.view.name.casefold())


def _match_model(
    view: RestaurantView,
    matches: list[DishView],
    min_price_paise: int | None,
    min_eta_minutes: int | None,
) -> RestaurantMatch:
    return RestaurantMatch(
        id=view.id,
        name=view.name,
        city=view.city,
        cuisine=view.cuisine,
        rating=view.rating,
        price_band=view.price_band,
        lat=view.lat,
        lng=view.lng,
        timezone=view.timezone,
        open_hours=view.open_hours,
        available=view.available,
        is_open=view.is_open,
        travel_minutes=view.travel_minutes,
        distance_km=view.distance_km,
        location_status=view.location_status,
        matching_dishes=matches,
        min_price_paise=min_price_paise,
        min_eta_minutes=min_eta_minutes,
    )


def page_info(
    total: int,
    filters: SearchFilters,
    rejected: Counter[ReasonCode],
    relaxations: list[Relaxation] | None = None,
) -> Page:
    size = filters.page_size
    return Page(
        page=filters.page,
        page_size=size,
        total=total,
        total_pages=(total + size - 1) // size,
        no_match_reasons=[]
        if total
        else [Reason(code=code, count=rejected[code]) for code in sorted(rejected)],
        safe_relaxations=[] if total else (relaxations or []),
    )


def window(filters: SearchFilters, offset: int | None = None) -> slice:
    start = (filters.page - 1) * filters.page_size if offset is None else offset
    return slice(start, start + filters.page_size)


@dataclass(frozen=True)
class Discovery:
    db: AsyncSession
    owner: UUID
    instant: datetime
    speed: int
    road_factor: float = 1.0
    buffer_minutes: int = 0

    async def _load(
        self, restaurant_id: str | None = None, dish_id: str | None = None
    ) -> tuple[Customer, list[CatalogVenue]]:
        customer = await search_customer(self.db, self.owner)
        venues = await read_catalog(self.db, customer.city.id, self.instant, restaurant_id, dish_id)
        if not venues and (restaurant_id or dish_id):
            raise HTTPException(404)
        return customer, venues

    async def _city_matches(self, user: Customer, f: SearchFilters) -> bool:
        if not f.city or f.city.casefold() == user.city.name.casefold():
            return True
        if not await city_exists(self.db, f.city):
            raise HTTPException(422)
        return False

    def _filter(
        self,
        user: Customer,
        venue: VenueLike,
        filters: SearchFilters,
        rejected: Counter[ReasonCode],
        *,
        menu: bool,
        view: RestaurantView | None = None,
    ) -> RestaurantMatch:
        if view is None:
            view = venue_view(
                venue,
                user,
                self.speed,
                road_factor=self.road_factor,
                buffer_minutes=self.buffer_minutes,
            )
        matches: list[DishView] = []
        reason = venue_rejection(venue, filters, menu)
        if reason:
            rejected[reason] += 1
        else:
            for item in venue.items:
                reason = rejection(item, view, user, filters, menu)
                if reason:
                    rejected[reason] += 1
                else:
                    matches.append(dish_view(item, view))
        rank_dishes(matches, filters.sort)
        etas = [d.eta_minutes for d in matches if d.eta_minutes is not None]
        return _match_model(
            view,
            matches,
            min((d.price_paise for d in matches), default=None),
            min(etas) if etas else None,
        )

    def _count_matches(
        self,
        user: Customer,
        venues: Sequence[VenueLike],
        filters: SearchFilters,
        *,
        menu: bool,
        views: dict[UUID, RestaurantView] | None = None,
    ) -> list[VenueLike]:
        matched: list[VenueLike] = []
        for venue in venues:
            if venue_rejection(venue, filters, menu) is not None:
                continue
            view = (
                views[venue.restaurant.id]
                if views is not None and venue.restaurant.id in views
                else venue_view(
                    venue,
                    user,
                    self.speed,
                    road_factor=self.road_factor,
                    buffer_minutes=self.buffer_minutes,
                )
            )
            if any(rejection(item, view, user, filters, menu) is None for item in venue.items):
                matched.append(venue)
        return matched

    def _safe_relaxations(
        self,
        user: Customer,
        venues: Sequence[VenueLike],
        f: SearchFilters,
        *,
        menu: bool,
        views: dict[UUID, RestaurantView] | None = None,
    ) -> list[Relaxation]:
        """Compute counterfactual matches without EVER relaxing diet, allergens or profile cap."""
        if views is None:
            views = {
                v.restaurant.id: venue_view(
                    v,
                    user,
                    self.speed,
                    road_factor=self.road_factor,
                    buffer_minutes=self.buffer_minutes,
                )
                for v in venues
            }
        suggestions: list[Relaxation] = []
        if f.open_now is True:
            relaxed = f.model_copy(update={"open_now": None})
            matched = self._count_matches(user, venues, relaxed, menu=menu, views=views)
            if matched:
                earliest = min(v.restaurant.opens_at for v in matched)
                label = (
                    f"Include closed venues (earliest opens {earliest:%H:%M} IST)"
                    if len(matched) == 1 or not menu
                    else f"Include closed menu (opens {earliest:%H:%M} IST)"
                )
                suggestions.append(
                    Relaxation(
                        key="open_now",
                        label=label,
                        match_count=len(matched),
                        next_value="false",
                    )
                )
        if f.max_price is not None:
            base = int(f.max_price)
            cap = None if user.budget_paise is None else user.budget_paise // 100
            for delta in (50, 100, 200):
                candidate = base + delta
                if cap is not None and candidate > cap:
                    continue
                relaxed = f.model_copy(update={"max_price": candidate})
                relaxed.__dict__.pop("max_paise", None)
                matched = self._count_matches(user, venues, relaxed, menu=menu, views=views)
                if matched:
                    suggestions.append(
                        Relaxation(
                            key="max_price",
                            label=f"Raise max price to ₹{candidate} (+₹{delta})",
                            match_count=len(matched),
                            next_value=str(candidate),
                        )
                    )
                    break
        if f.max_eta is not None:
            for delta in (10, 20, 30):
                candidate = f.max_eta + delta
                relaxed = f.model_copy(update={"max_eta": candidate})
                matched = self._count_matches(user, venues, relaxed, menu=menu, views=views)
                if matched:
                    suggestions.append(
                        Relaxation(
                            key="max_eta",
                            label=f"Allow up to {candidate} min (+{delta} min)",
                            match_count=len(matched),
                            next_value=str(candidate),
                        )
                    )
                    break
        if (
            f.spice_level is not None
            or f.min_spice_level is not None
            or f.max_spice_level is not None
        ):
            relaxed = f.model_copy(
                update={
                    "spice_level": None,
                    "min_spice_level": None,
                    "max_spice_level": None,
                }
            )
            matched = self._count_matches(user, venues, relaxed, menu=menu, views=views)
            if matched:
                suggestions.append(
                    Relaxation(
                        key="spice",
                        label="Remove spice level filter",
                        match_count=len(matched),
                        next_value=None,
                    )
                )
        if f.min_rating is not None or f.min_dish_rating is not None:
            relaxed = f.model_copy(update={"min_rating": None, "min_dish_rating": None})
            matched = self._count_matches(user, venues, relaxed, menu=menu, views=views)
            if matched:
                suggestions.append(
                    Relaxation(
                        key="min_rating",
                        label="Remove minimum rating filter",
                        match_count=len(matched),
                        next_value=None,
                    )
                )
        return suggestions

    async def restaurants(self, f: SearchFilters, *, offset: int | None = None) -> RestaurantPage:
        user, venues = await self._load()
        rejected: Counter[ReasonCode] = Counter()
        candidates: list[_Candidate] = []
        views: dict[UUID, RestaurantView] = {}
        city_ok = await self._city_matches(user, f)
        if not city_ok:
            rejected["CITY_MISMATCH"] += 1
        elif not venues:
            rejected["NO_RESTAURANT_MATCH"] += 1
        else:
            # Defer DishView construction until after paging (skip entirely for summary=True).
            for venue in venues:
                view = venue_view(
                    venue,
                    user,
                    self.speed,
                    road_factor=self.road_factor,
                    buffer_minutes=self.buffer_minutes,
                )
                views[venue.restaurant.id] = view
                reason = venue_rejection(venue, f, False)
                if reason:
                    rejected[reason] += 1
                    continue
                minutes = view.travel_minutes
                can_estimate = minutes is not None and view.is_open
                matched_items: list[ItemLike] = []
                min_price: int | None = None
                max_price: int | None = None
                min_eta: int | None = None
                for item in venue.items:
                    reason = rejection(item, view, user, f, False)
                    if reason:
                        rejected[reason] += 1
                        continue
                    if not f.summary:
                        matched_items.append(item)
                    price = item.dish.price_paise
                    if min_price is None or price < min_price:
                        min_price = price
                    if max_price is None or price > max_price:
                        max_price = price
                    if can_estimate and minutes is not None:
                        eta = minutes + item.dish.prep_minutes
                        if min_eta is None or eta < min_eta:
                            min_eta = eta
                if min_price is not None and max_price is not None:
                    candidates.append(
                        _Candidate(view, matched_items, min_price, max_price, min_eta)
                    )
        _rank_candidates(candidates, f.sort)
        relaxations = (
            self._safe_relaxations(user, venues, f, menu=False, views=views)
            if not candidates and city_ok and venues
            else []
        )
        page = page_info(len(candidates), f, rejected, relaxations)
        sliced: list[RestaurantMatch] = []
        for candidate in candidates[window(f, offset)]:
            matches: list[DishView] = []
            if not f.summary:
                matches = [dish_view(item, candidate.view) for item in candidate.items]
                rank_dishes(matches, f.sort)
            sliced.append(
                _match_model(
                    candidate.view,
                    matches,
                    candidate.min_price_paise,
                    candidate.min_eta_minutes,
                )
            )
        return RestaurantPage(**page.model_dump(), restaurants=sliced)

    async def menu(
        self, restaurant_id: str, f: SearchFilters, *, offset: int | None = None
    ) -> MenuPage:
        user, venues = await self._load(restaurant_id)
        rejected: Counter[ReasonCode] = Counter()
        city_ok = await self._city_matches(user, f)
        if city_ok:
            result = self._filter(user, venues[0], f, rejected, menu=True)
            dishes = result.matching_dishes
            view: RestaurantView = result
        else:
            rejected["CITY_MISMATCH"] += 1
            view = venue_view(
                venues[0],
                user,
                self.speed,
                road_factor=self.road_factor,
                buffer_minutes=self.buffer_minutes,
            )
            dishes = []
        relaxations = (
            self._safe_relaxations(
                user, venues, f, menu=True, views={venues[0].restaurant.id: view}
            )
            if not dishes and city_ok
            else []
        )
        page = page_info(len(dishes), f, rejected, relaxations)
        return MenuPage(**page.model_dump(), restaurant=view, dishes=dishes[window(f, offset)])

    async def restaurant(self, restaurant_id: str) -> RestaurantView:
        user, venues = await self._load(restaurant_id)
        return venue_view(
            venues[0],
            user,
            self.speed,
            road_factor=self.road_factor,
            buffer_minutes=self.buffer_minutes,
        )

    async def dish(self, dish_id: str) -> DishView:
        user, venues = await self._load(dish_id=dish_id)
        venue = venues[0]
        view = venue_view(
            venue,
            user,
            self.speed,
            road_factor=self.road_factor,
            buffer_minutes=self.buffer_minutes,
        )
        item = venue.items[0]
        if rejection(item, view, user, SearchFilters(), True):
            raise HTTPException(404)
        return dish_view(item, view)
