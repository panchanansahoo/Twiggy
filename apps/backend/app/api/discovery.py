from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from app.api.dependencies import ReadAuthenticated, ReadSession, read_protected
from app.schemas.discovery import DishView, MenuPage, RestaurantPage, RestaurantView, SearchFilters
from app.services.discovery import Discovery

router = APIRouter(prefix="/api", dependencies=read_protected, tags=["Discovery"])
RestaurantId = Annotated[str, Path(pattern=r"^R[0-9]{3}$")]
DishId = Annotated[str, Path(pattern=r"^D[0-9]{4}$")]
Filters = Annotated[SearchFilters, Query()]


def no_filters(request: Request) -> None:
    # Reject unused constraints on single-resource lookups.
    if request.query_params:
        raise HTTPException(422)


def now() -> datetime:
    return datetime.now(UTC)


async def discovery(
    request: Request,
    principal: ReadAuthenticated,
    db: ReadSession,
    instant: Annotated[datetime, Depends(now)],
) -> Discovery:
    params = request.query_params
    if any(len(params.getlist(k)) > 1 for k in params if k != "exclude_allergens"):
        raise HTTPException(422)
    settings = request.app.state.settings
    return Discovery(
        db,
        principal.user_id,
        instant,
        settings.travel_speed_kmh,
        road_factor=settings.travel_road_factor,
        buffer_minutes=settings.travel_buffer_minutes,
    )


Catalog = Annotated[Discovery, Depends(discovery)]


@router.get("/restaurants")
async def search_restaurants(filters: Filters, catalog: Catalog) -> RestaurantPage:
    """Search the profile city. Every matching dish passes all requested and saved limits."""
    return await catalog.restaurants(filters)


@router.get("/restaurants/{restaurant_id}", dependencies=[Depends(no_filters)])
async def restaurant(restaurant_id: RestaurantId, catalog: Catalog) -> RestaurantView:
    """Read the venue's current local availability and estimated travel time."""
    return await catalog.restaurant(restaurant_id)


@router.get("/restaurants/{restaurant_id}/menu")
async def get_menu(restaurant_id: RestaurantId, filters: Filters, catalog: Catalog) -> MenuPage:
    """Filter and paginate eligible menu entries by source ID."""
    return await catalog.menu(restaurant_id, filters)


@router.get("/dishes/{dish_id}", dependencies=[Depends(no_filters)])
async def dish(dish_id: DishId, catalog: Catalog) -> DishView:
    """Read a single dish when compatible with the current profile."""
    return await catalog.dish(dish_id)
