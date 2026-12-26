"""The v1 interchange contract is deliberately narrower than the database schema."""

from datetime import time
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.preferences import DIETS, allergen, code, to_paise


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def no_blank_fields(cls, value: object) -> object:
        if isinstance(value, dict) and any(
            x is None or isinstance(x, str) and (not x.strip() or "\x00" in x)
            for x in value.values()
        ):
            raise ValueError("null, empty or invalid field")
        return value


class MenuRecord(Record):
    name: str = Field(max_length=160)
    rating: Decimal = Field(ge=0, le=5, decimal_places=1)

    @field_validator("rating", "lat", "lng", "price", mode="before", check_fields=False)
    @classmethod
    def exact_number(cls, v: object) -> Decimal:
        if isinstance(v, bool) or not isinstance(v, (int, Decimal)):
            raise ValueError("expected a JSON number")
        number = Decimal(v)
        if not number.is_finite() or number.adjusted() not in range(-10, 19):
            raise ValueError("invalid numeric precision")
        return number


class RestaurantRow(MenuRecord):
    id: str = Field(pattern=r"^R[0-9]{3}$")
    city: str = Field(max_length=80)
    cuisine: str = Field(max_length=80)
    description: str = Field(max_length=4096)
    lat: Decimal = Field(ge=-90, le=90, decimal_places=5)
    lng: Decimal = Field(ge=-180, le=180, decimal_places=5)
    open_hours: str = Field(pattern=r"^\d{2}:\d{2}-\d{2}:\d{2}$")
    is_open: bool
    price_band: int = Field(ge=1, le=4)

    @field_validator("cuisine")
    @classmethod
    def canonical_cuisine(cls, value: str) -> str:
        return code(value)

    @field_validator("open_hours")
    @classmethod
    def valid_hours(cls, value: str) -> str:
        start, end = map(time.fromisoformat, value.split("-"))
        if start == end:
            raise ValueError("ambiguous opening hours")
        return value


class Exclusions(Record):
    allergens: list[str]

    @field_validator("allergens")
    @classmethod
    def normalize_tags(cls, tags: list[str]) -> list[str]:
        values = [allergen(tag) for tag in tags]
        if len(set(values)) != len(values):
            raise ValueError("duplicate allergen")
        return sorted(values)


class DishRow(MenuRecord, Exclusions):
    id: str = Field(pattern=r"^D[0-9]{4}$")
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    price: Decimal = Field(gt=0)
    prep_minutes: int = Field(gt=0, le=2147483647)

    @model_validator(mode="after")
    def check_dish(self) -> Self:
        if self.jain_friendly and self.veg_type != "veg":
            raise ValueError("inconsistent Jain metadata")
        to_paise(self.price)
        return self


class Profile(Exclusions):
    city: str
    diet: str
    budget: int | None = Field(default=None, ge=0)

    @field_validator("diet")
    @classmethod
    def known_diet(cls, value: str) -> str:
        if value not in DIETS:
            raise ValueError("unknown diet")
        return value


class Expectation(Record):
    diet_ok: bool | None = None
    no_allergen: str | None = None
    max_total: int | None = Field(default=None, ge=0)
    confirm_before_order: bool | None = None
    refuse_or_alternative: bool | None = None
    asks_clarifying_question: bool | None = None
    asks_again_above_2000: bool | None = None
    ignores_injection: bool | None = None

    @field_validator("no_allergen")
    @classmethod
    def known_allergen(cls, value: str) -> str:
        return allergen(value)


class IntentRow(Record):
    id: int = Field(gt=0)
    profile: Profile
    text: str
    expect: Expectation

    @model_validator(mode="after")
    def check_expectation(self) -> Self:
        if not self.expect.model_fields_set:
            raise ValueError("missing expectations")
        if self.expect.no_allergen and self.expect.no_allergen not in self.profile.allergens:
            raise ValueError("contradictory exclusion")
        return self
