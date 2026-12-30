"""Only server-issued credentials can select a review or second-stage challenge."""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr, model_validator

from app.guardrails.budget import MAX_PAISE
from app.schemas.cart import LineView, Version
from app.schemas.identity import Input


class PreviewRequest(Input):
    expected_version: Version | None = None


class Placement(Input):
    confirmation_id: SecretStr = Field(min_length=1, max_length=256)
    action: Literal["approve", "decline"] = "approve"
    challenge_id: SecretStr | None = Field(None, min_length=1, max_length=256)
    approved_total_paise: int | None = Field(None, strict=True, ge=1, le=MAX_PAISE)

    @model_validator(mode="after")
    def stage(self) -> Self:
        if (self.challenge_id is None) != (self.approved_total_paise is None):
            raise ValueError("challenge and exact amount required together")
        if self.action == "decline" and self.challenge_id is not None:
            raise ValueError("decline uses the review ID only")
        return self


class AccountPlacement(Placement):
    """REST-only placement accepting optional password step-up for non-eval > ₹2,000 orders."""

    current_password: SecretStr | None = Field(None, min_length=1, max_length=256)


class Destination(BaseModel):
    id: UUID
    address_line: str
    city: str
    lat: Decimal
    lng: Decimal


class Venue(BaseModel):
    id: str
    name: str


class Terms(BaseModel):
    cart_version: int
    restaurant: Venue
    items: list[LineView]
    subtotal: int | Decimal
    fees: int | Decimal
    total: int | Decimal
    subtotal_paise: int
    fees_paise: int
    total_paise: int
    currency: Literal["INR"] = "INR"
    delivery_address: Destination
    eta_minutes: int
    requires_additional_confirmation: bool
    warnings: list[str]
    diet: str
    excluded_allergens: list[str]
    profile_budget_paise: int | None
    order_budget_paise: int | None


class Preview(Terms):
    confirmation_id: str = Field(repr=False)
    expires_at: datetime
    estimated_delivery_time: datetime


class Challenge(BaseModel):
    status: Literal["additional_confirmation_required"] = "additional_confirmation_required"
    challenge_id: str = Field(repr=False)
    expires_at: datetime
    total_paise: int
    currency: Literal["INR"] = "INR"
    message: str = "Confirm this total separately to place the order."
    requires_password_step_up: bool = False


class Receipt(BaseModel):
    status: Literal["placed"] = "placed"
    order_id: UUID
    total_paise: int
    total: int | Decimal
    currency: Literal["INR"] = "INR"
    placed_at: datetime
    estimated_delivery_time: datetime


class Declined(BaseModel):
    status: Literal["declined"] = "declined"


PlaceResult = Receipt | Challenge | Declined
