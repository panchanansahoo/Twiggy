"""Transport names and projections for the shared discovery engine."""

from typing import Annotated

from pydantic import Field, ValidationError

from app.guardrails.errors import Code, Denied
from app.schemas.discovery import (
    DishView,
    Rupees,
    SearchFilters,
    SearchText,
    Stars,
)
from app.schemas.identity import DietCode, Input
from app.schemas.mcp_catalog import Dish, Match, MenuResult, SearchResult, Venue
from app.services.cart import CartService
from app.services.discovery import Discovery


class Filters(Input):
    query: SearchText | None = None
    city: SearchText | None = None
    cuisine: SearchText | None = None
    diet: DietCode | None = None
    veg: bool | None = Field(default=None, strict=True)
    max_price: Rupees | None = Field(default=None, description="Inclusive rupees per dish")
    min_rating: Stars | None = Field(
        default=None, description="Restaurant rating on search, dish rating on menu"
    )
    max_eta_minutes: int | None = Field(default=None, ge=0, le=2_147_483_647, strict=True)
    spice_level: int | None = Field(default=None, ge=0, le=5, strict=True)
    exclude_allergens: list[Annotated[str, Field(max_length=256)]] = Field(
        default_factory=list, max_length=32
    )
    open_now: bool | None = Field(default=None, strict=True)
    limit: int = Field(default=5, ge=1, le=50, strict=True)
    offset: int = Field(default=0, ge=0, le=2147483647, strict=True)

    def commerce(self) -> SearchFilters:
        # Let the Commerce model normalize allergen aliases and validate every bound.
        try:
            return SearchFilters(
                query=self.query,
                city=self.city,
                cuisine=self.cuisine,
                diet=self.diet,
                vegetarian=self.veg,
                max_price=self.max_price,
                min_rating=self.min_rating,
                max_eta=self.max_eta_minutes,
                spice_level=self.spice_level,
                exclude_allergens=self.exclude_allergens,
                open_now=self.open_now,
                page_size=self.limit,
            )
        except ValidationError as exc:
            raise Denied(Code.VALIDATION_ERROR) from exc


class MenuFilters(Filters):
    restaurant_id: Annotated[str, Field(pattern=r"^R[0-9]{3}$")]
    limit: int = Field(default=50, ge=1, le=50, strict=True)


def _dish(item: DishView) -> Dish:
    # Discovery has already removed disabled or incompatible dishes. Closed
    # kitchens remain browsable but cannot supply an order right now.
    return Dish(
        **item.model_dump(),
        dish_id=item.id,
        veg=item.veg_type == "veg",
        available=item.is_open,
        eligible=item.is_open,
    )


def _catalog(service: CartService) -> Discovery:
    return Discovery(
        service.db,
        service.owner.user_id,
        service.clock(),
        service.config.travel_speed_kmh,
        road_factor=service.config.travel_road_factor,
        buffer_minutes=service.config.travel_buffer_minutes,
    )


async def search_restaurants(service: CartService, filters: Filters) -> SearchResult:
    result = await _catalog(service).restaurants(filters.commerce(), offset=filters.offset)
    matches = [
        Match(
            **r.model_dump(exclude={"matching_dishes"}),
            restaurant_id=r.id,
            matching_dishes=[_dish(d) for d in r.matching_dishes],
        )
        for r in result.restaurants
    ]
    return SearchResult(
        restaurants=matches,
        total=result.total,
        limit=filters.limit,
        offset=filters.offset,
        no_match_reasons=result.no_match_reasons,
    )


async def get_menu(service: CartService, filters: MenuFilters) -> MenuResult:
    result = await _catalog(service).menu(
        filters.restaurant_id, filters.commerce(), offset=filters.offset
    )
    venue = result.restaurant
    return MenuResult(
        restaurant=Venue(**venue.model_dump(exclude={"matching_dishes"}), restaurant_id=venue.id),
        dishes=[_dish(item) for item in result.dishes],
        total=result.total,
        limit=filters.limit,
        offset=filters.offset,
        no_match_reasons=result.no_match_reasons,
    )
