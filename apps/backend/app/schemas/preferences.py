"""Historical facts and revalidated suggestions are deliberately separate types."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.guardrails.errors import Code
from app.schemas.cart import Conditions
from app.schemas.identity import Input
from app.schemas.tracking import PurchasedItem, Summary

Meal = Literal["breakfast", "lunch", "dinner", "late"]
DayKind = Literal["weekday", "weekend"]
Spice = Annotated[int, Field(strict=True, ge=0, le=5)]


class MemoryHint(BaseModel):
    category: Literal[
        "like", "dislike", "cuisine", "spice", "restaurant", "dish", "meal_habit", "note"
    ]
    polarity: Literal["positive", "negative", "neutral"]
    canonical_key: str
    display_text: str
    meal: Meal | None = None
    source: Literal["explicit", "inferred"]
    pinned: bool = False
    confidence: float = Field(ge=0.0, le=1.0)


class PreferencesQuery(Input):
    meal: Meal | None = None


class PreferencePatch(Input):
    preferred_cuisine: str | None = Field(default=None, min_length=1, max_length=80)
    preferred_restaurant: str | None = Field(default=None, pattern=r"^R[0-9]{3}$")
    preferred_spice_level: Spice | None = None


class DishFrequency(BaseModel):
    dish_id: str
    name: str
    units: int
    orders: int
    recency_score: float = 0.0
    streak: int = 0


class Favorite(BaseModel):
    restaurant_id: str
    name: str
    orders: int
    recency_score: float = 0.0


class CuisineCount(BaseModel):
    cuisine: str
    orders: int
    recency_score: float = 0.0


class MealCount(BaseModel):
    meal: Meal
    orders: int


class SpendingRange(BaseModel):
    low_paise: int
    high_paise: int


class Preferences(BaseModel):
    completed_orders: int
    explicit: PreferencePatch
    preferred_cuisine: str | None
    preferred_spice_level: Spice | None
    preferred_restaurant: str | None
    spending_range: SpendingRange | None
    frequent_dishes: list[DishFrequency]
    favorite_restaurants: list[Favorite]
    cuisines: list[CuisineCount]
    meals: list[MealCount]
    day_kind: DayKind | None = None
    meal_day_dishes: list[DishFrequency] = Field(default_factory=list)
    soft_memories: list[MemoryHint] = Field(default_factory=list)


class HistoryQuery(Input):
    page: int = Field(1, ge=1, le=1000000, strict=True)
    limit: int = Field(10, ge=1, le=25, strict=True)


class PastOrder(Summary):
    items: list[PurchasedItem]


class History(BaseModel):
    orders: list[PastOrder]
    total: int
    page: int
    limit: int


class UsualQuery(Conditions):
    meal: Meal | None = None
    latest: bool = False
    max_eta_minutes: int | None = Field(None, ge=0, strict=True)
    cuisine: str | None = Field(None, min_length=1, max_length=80)
    spice_level: Spice | None = None
    max_spice: int | None = Field(None, strict=True, ge=-1, le=5)


class AcceptUsual(UsualQuery):
    offer_id: str = Field(pattern=r"^[a-f0-9]{64}$")


class Suggestion(BaseModel):
    status: Literal["empty", "blocked", "ready"]
    reason: Code | None = None
    frequency: int = 0
    meal: Meal | None = None
    restaurant_id: str | None = None
    restaurant: str | None = None
    cuisine: str | None = None
    previous_total_paise: int | None = None
    total_paise: int | None = None
    fees_paise: int | None = None
    eta_minutes: int | None = None
    items: list[PurchasedItem] = Field(default_factory=list)
    offer_id: str | None = None
