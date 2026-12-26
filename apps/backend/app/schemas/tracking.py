"""Public lifecycle status names are uppercase. Checkout operation outcomes stay unchanged."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.orders import Destination, Venue


class Status(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class Event(BaseModel):
    order_id: UUID
    sequence: int
    status: Status
    created_at: datetime


class Summary(BaseModel):
    order_id: UUID
    restaurant: Venue
    status: Status
    can_cancel: bool
    placed_at: datetime
    updated_at: datetime
    next_transition_at: datetime | None
    estimated_delivery_time: datetime | None
    total: int | Decimal
    total_paise: int
    currency: Literal["INR"] = "INR"


class OrderPage(BaseModel):
    orders: list[Summary]
    page: int
    page_size: int
    total: int


class Tracking(Summary):
    history: list[Event]


class PurchasedItem(BaseModel):
    dish_id: str
    name: str
    unit_price_paise: int
    quantity: int
    line_total_paise: int


class SafetyCertificate(BaseModel):
    """Non-secret deterministic audit summary of checks verified at placement."""

    effective_diet: str | None
    excluded_allergens: list[str]
    profile_budget_paise: int | None
    order_budget_paise: int | None
    total_paise: int
    fees_paise: int
    budget_passed: bool
    approval_stages_required: int
    approval_stages_completed: int
    confirmed_at: datetime | None
    second_confirmed_at: datetime | None
    opening_hours_verified: bool
    description_excluded: bool
    verification_code: str


class Details(Tracking):
    delivery_address: Destination | None
    items: list[PurchasedItem]
    subtotal_paise: int
    fees_paise: int
    safety_certificate: SafetyCertificate | None = None
