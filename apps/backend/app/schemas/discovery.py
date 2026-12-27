"""Typed inputs for both collections and allowlisted public catalog projections."""

import re
from decimal import Decimal
from functools import cached_property
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.preferences import allergen, to_paise
from app.schemas.identity import DietCode

SearchText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Sort = Literal["recommended", "rating_desc", "price_asc", "price_desc", "eta_asc", "name_asc"]


def amount(value: object) -> Decimal:
    if not re.fullmatch(r"[0-9]{1,17}(?:\.[0-9]{1,2})?", str(value)):
        raise ValueError("use decimal rupees with at most two places")
    result = Decimal(str(value))
    to_paise(result)
    return result


Rupees = Annotated[Decimal, BeforeValidator(amount)]
Stars = Annotated[Decimal, Field(ge=0, le=5, allow_inf_nan=False)]
Spice = Annotated[int, Field(ge=0, le=5)]


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    city: SearchText | None = None
    query: SearchText | None = Field(None, description="Restaurant, cuisine or dish name")
    restaurant_name: SearchText | None = None
    dish_name: SearchText | None = None
    cuisine: SearchText | None = None
    diet: DietCode | None = None
    vegetarian: bool | None = None
    jain_friendly: bool | None = None
    exclude_allergens: list[Annotated[str, Field(max_length=256)]] = Field(
        default_factory=list, max_length=32
    )
    min_rating: Stars | None = Field(
        None, description="Restaurant rating on search, dish rating on menus"
    )
    min_dish_rating: Stars | None = None
    min_price: Rupees | None = Field(None, description="Inclusive rupees")
    max_price: Rupees | None = Field(None, description="Inclusive rupees")
    max_eta: int | None = Field(
        None, ge=0, le=2_147_483_647, description="Maximum estimated duration in minutes"
    )
    spice_level: Spice | None = None
    min_spice_level: Spice | None = None
    max_spice_level: Spice | None = None
    availability: bool | None = Field(None, description="Catalog availability flag")
    open_now: bool | None = Field(None, description="Availability and current local hours")
    summary: bool = Field(
        False,
        description="Omit matching_dishes array on browse listings while keeping min price/ETA",
    )
    sort: Sort = "recommended"
    page: int = Field(1, ge=1, le=1000000)
    page_size: int = Field(20, ge=1, le=50)

    @cached_property
    def min_paise(self) -> int | None:
        return None if self.min_price is None else to_paise(self.min_price)

    @cached_property
    def max_paise(self) -> int | None:
        return None if self.max_price is None else to_paise(self.max_price)

    @field_validator("city", "query", "restaurant_name", "dish_name", "cuisine")
    @classmethod
    def reject_null(cls, value: str | None) -> str | None:
        if value and "\x00" in value:
            raise ValueError("invalid character")
        return value

    @field_validator("exclude_allergens")
    @classmethod
    def exclusions(cls, values: list[str]) -> list[str]:
        tags = [allergen(tag) for value in values for tag in value.split(",")]
        if len(tags) > 32:
            raise ValueError("too many exclusions")
        return sorted(set(tags))

    @model_validator(mode="after")
    def valid_bounds(self) -> Self:
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("invalid price range")
        low = self.min_spice_level if self.min_spice_level is not None else 0
        high = self.max_spice_level if self.max_spice_level is not None else 5
        if low > high or (self.spice_level is not None and not low <= self.spice_level <= high):
            raise ValueError("invalid spice range")
        return self


class DishView(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    rating: float
    price: int | Decimal
    price_paise: int
    prep_minutes: int
    travel_minutes: int | None
    location_status: Literal["known", "missing_coordinates"]
    eta_minutes: int | None
    eta_status: Literal["estimated", "closed", "missing_coordinates"]
    is_open: bool


class RestaurantView(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    lat: Decimal
    lng: Decimal
    price_band: int
    timezone: str
    open_hours: str
    available: bool
    is_open: bool
    distance_km: float | None
    travel_minutes: int | None
    location_status: Literal["known", "missing_coordinates"]


class RestaurantMatch(RestaurantView):
    matching_dishes: list[DishView]
    min_price_paise: int | None = None
    min_eta_minutes: int | None = None


ReasonCode = Literal[
    "CITY_MISMATCH",
    "NO_RESTAURANT_MATCH",
    "AVAILABILITY",
    "OPEN_HOURS",
    "NO_DISH_MATCH",
    "DIET",
    "ALLERGEN",
    "SAFETY_INFORMATION_MISSING",
    "BUDGET",
    "PRICE",
    "SPICE",
    "RATING",
    "MISSING_LOCATION",
    "ETA",
    "EMPTY_MENU",
]


class Reason(BaseModel):
    code: ReasonCode
    count: int


RelaxationKey = Literal["open_now", "max_price", "max_eta", "spice", "min_rating"]


class Relaxation(BaseModel):
    """Counterfactual suggestion that never relaxes diet, allergens or profile budget."""

    key: RelaxationKey
    label: str
    match_count: int
    next_value: str | None = None


class Page(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int
    no_match_reasons: list[Reason]
    safe_relaxations: list[Relaxation] = Field(default_factory=list)


class RestaurantPage(Page):
    restaurants: list[RestaurantMatch]


class MenuPage(Page):
    restaurant: RestaurantView
    dishes: list[DishView]
