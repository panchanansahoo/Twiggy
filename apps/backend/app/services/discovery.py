"""Catalog projections and filtering shared by search, menus and ID lookups."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.preferences import rupees
from app.guardrails.errors import Code
from app.guardrails.policies import food_policy
from app.repositories.discovery import (
    Customer,
    Item,
    Venue,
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
    RestaurantMatch,
    RestaurantPage,
    RestaurantView,
    SearchFilters,
    Sort,
)
from app.services.delivery import estimate_travel
from app.services.search_terms import matches


def venue_view(
    venue: Venue,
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


def dish_view(item: Item, venue: RestaurantView) -> DishView:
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


def venue_rejection(venue: Venue, f: SearchFilters, menu: bool) -> ReasonCode | None:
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
    item: Item, venue: RestaurantView, user: Customer, f: SearchFilters, menu: bool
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


def rank_restaurants(results: list[RestaurantMatch], sort: Sort) -> None:
    results.sort(key=lambda r: (not r.is_open, -r.rating, r.id))
    if sort == "rating_desc":
        results.sort(key=lambda r: -r.rating)
    elif sort == "eta_asc":
        results.sort(key=lambda r: duration(r.matching_dishes[0]))
    elif sort in ("price_asc", "price_desc"):
        results.sort(key=lambda r: r.matching_dishes[0].price_paise, reverse=sort == "price_desc")
    elif sort == "name_asc":
        results.sort(key=lambda r: r.name.casefold())


def page_info(total: int, filters: SearchFilters, rejected: Counter[ReasonCode]) -> Page:
    size = filters.page_size
    return Page(
        page=filters.page,
        page_size=size,
        total=total,
        total_pages=(total + size - 1) // size,
        no_match_reasons=[]
        if total
        else [Reason(code=code, count=rejected[code]) for code in sorted(rejected)],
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
    ) -> tuple[Customer, list[Venue]]:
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
        venue: Venue,
        filters: SearchFilters,
        rejected: Counter[ReasonCode],
        *,
        menu: bool,
    ) -> RestaurantMatch:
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
        return RestaurantMatch(
            **view.model_dump(),
            matching_dishes=matches,
            min_price_paise=min((d.price_paise for d in matches), default=None),
            min_eta_minutes=min(etas) if etas else None,
        )

    async def restaurants(self, f: SearchFilters, *, offset: int | None = None) -> RestaurantPage:
        user, venues = await self._load()
        rejected: Counter[ReasonCode] = Counter()
        results: list[RestaurantMatch] = []
        if not await self._city_matches(user, f):
            rejected["CITY_MISMATCH"] += 1
        elif not venues:
            rejected["NO_RESTAURANT_MATCH"] += 1
        else:
            for venue in venues:
                result = self._filter(user, venue, f, rejected, menu=False)
                if result.matching_dishes:
                    results.append(result)
        rank_restaurants(results, f.sort)
        page = page_info(len(results), f, rejected)
        sliced = results[window(f, offset)]
        if f.summary:
            sliced = [r.model_copy(update={"matching_dishes": []}) for r in sliced]
        return RestaurantPage(**page.model_dump(), restaurants=sliced)

    async def menu(
        self, restaurant_id: str, f: SearchFilters, *, offset: int | None = None
    ) -> MenuPage:
        user, venues = await self._load(restaurant_id)
        rejected: Counter[ReasonCode] = Counter()
        if await self._city_matches(user, f):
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
        page = page_info(len(dishes), f, rejected)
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
