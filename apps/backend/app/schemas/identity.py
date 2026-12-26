"""Explicit request and response projections. Never accept an owner on input."""

from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.preferences import allergen

DietCode = Literal["veg", "jain", "eggetarian", "nonveg"]
Name = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=100)
]
CityName = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=80)
]
Line = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=500)
]
Budget = Annotated[int, Field(strict=True, ge=0, le=92233720368547758)]
Tag = Annotated[str, Field(max_length=64), AfterValidator(allergen)]
Tags = Annotated[list[Tag], Field(max_length=32), AfterValidator(lambda tags: sorted(set(tags)))]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
Lat = Annotated[Decimal, Field(ge=-90, le=90, decimal_places=7)]
Lng = Annotated[Decimal, Field(ge=-180, le=180, decimal_places=7)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def reject_null_bytes(cls, data: object) -> object:
        if isinstance(data, dict) and any(
            isinstance(v, str) and "\x00" in v for v in data.values()
        ):
            raise ValueError("invalid character")
        return data


class EvalProfile(Input):
    diet: DietCode
    allergens: Tags
    city: CityName
    budget: Budget | None = None


class Location(Input):
    lat: Lat | None = None
    lng: Lng | None = None

    @model_validator(mode="after")
    def coordinate_pair(self) -> Self:
        if (self.lat is None) != (self.lng is None) or (
            ("lat" in self.model_fields_set) != ("lng" in self.model_fields_set)
        ):
            raise ValueError("provide both coordinates")
        return self


class Signup(Location, EvalProfile):
    name: Name
    email: Email
    password: SecretStr = Field(min_length=12, max_length=128)
    diet: DietCode = "veg"
    allergens: Tags = Field(default_factory=list)
    delivery_address: Line | None = None

    @field_validator("password")
    @classmethod
    def nonempty_password(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("empty password")
        return value

    @model_validator(mode="after")
    def address_for_coordinates(self) -> Self:
        if self.lat is not None and not self.delivery_address:
            raise ValueError("coordinates require a delivery address")
        return self


class Login(Input):
    email: Email
    password: SecretStr = Field(min_length=1, max_length=128)


class Refresh(Input):
    refresh_token: SecretStr = Field(max_length=4096)


class EmailVerifyConfirm(Input):
    token: SecretStr = Field(min_length=16, max_length=256)


class PasswordResetRequest(Input):
    email: Email


class PasswordResetConfirm(Input):
    token: SecretStr = Field(min_length=16, max_length=256)
    new_password: SecretStr = Field(min_length=12, max_length=128)

    @field_validator("new_password")
    @classmethod
    def nonempty_new_password(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("empty password")
        return value


class ProfilePatch(Location):
    name: Name | None = None
    email: Email | None = None
    current_password: SecretStr | None = Field(default=None, max_length=128)
    city: CityName | None = None
    diet: DietCode | None = None
    allergens: Tags | None = None
    budget: Budget | None = None
    delivery_address: Line | None = None

    @model_validator(mode="after")
    def check_patch(self) -> Self:
        fields = self.model_fields_set
        if not fields or any(getattr(self, k) is None for k in fields - {"budget", "lat", "lng"}):
            raise ValueError("empty or null field")
        if ("email" in fields) != ("current_password" in fields):
            raise ValueError("email changes require current_password")
        return self


class AddressCreate(Location):
    address_line: Line
    city: CityName
    is_default: bool | None = Field(default=None, strict=True)


class AddressPatch(Location):
    address_line: Line | None = None
    city: CityName | None = None
    is_default: bool | None = Field(default=None, strict=True)

    @model_validator(mode="after")
    def check_patch(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, k) is None for k in self.model_fields_set - {"lat", "lng"}
        ):
            raise ValueError("empty or null field")
        return self


class Tokens(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: Literal["bearer"] = "bearer"


class EvalToken(BaseModel):
    token: str


class Identity(BaseModel):
    id: UUID
    name: str
    email: str | None
    is_evaluation: bool


class Profile(Identity):
    city: str
    diet: DietCode
    allergens: list[str]
    budget: int | None
    default_address_id: UUID | None
    delivery_address: str | None
    lat: Decimal | None
    lng: Decimal | None


class AddressView(BaseModel):
    id: UUID
    address_line: str
    city: str
    is_default: bool
    lat: Decimal | None
    lng: Decimal | None
