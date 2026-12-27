"""Durable conversational context. Credentials live outside the graph."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.cart import CartView
from app.schemas.memory import ProfileUpdateProposal
from app.schemas.preferences import AcceptUsual


class Choice(BaseModel):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    name: str
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    restaurant: str
    cuisine: str
    price_paise: int
    spice_level: int
    rating: float
    eta_minutes: int | None
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    reasons: list[str] = Field(default_factory=list)


class Constraints(BaseModel):
    query: str | None = None
    city: str | None = None
    same_restaurant: bool = False
    cheaper_than: int | None = None
    max_spice: int | None = None
    unresolved: set[str] = Field(default_factory=set)

    @property
    def blocked(self) -> str | None:
        return next(
            (
                k
                for k in ("unsupported", "allergen", "diet", "budget", "spice")
                if k in self.unresolved
            ),
            None,
        )


class PendingMeal(BaseModel):
    message_id: UUID
    request: AcceptUsual


class PendingProfileUpdate(BaseModel):
    message_id: UUID
    update: ProfileUpdateProposal


class PendingForgetAll(BaseModel):
    message_id: UUID


class Memory(BaseModel):
    language: str = "en"
    model_config = ConfigDict(extra="forbid")
    authenticated_user: UUID
    conversation_id: UUID
    messages: list[str] = Field(default_factory=list)
    detected_intent: str = ""
    active_constraints: Constraints = Field(default_factory=Constraints)
    temporary_diet_restrictions: str | None = None
    temporary_allergen_restrictions: list[str] = Field(default_factory=list)
    budget: int | None = None  # inclusive whole rupees submitted to Commerce
    maximum_eta: int | None = None
    preferred_cuisine: str | None = None
    preferred_spice_level: int | None = None
    selected_restaurant: str | None = None
    candidate_dishes: list[Choice] = Field(default_factory=list)
    selected_dish: str | None = None
    cart_snapshot: CartView | None = None
    pending_clarification: str | None = None
    pending_meal: PendingMeal | None = None
    pending_profile_update: PendingProfileUpdate | None = None
    pending_forget_all: PendingForgetAll | None = None
    pending_quantity: int | None = None
    pending_confirmation: UUID | None = None  # public assistant message ID only
    confirmation_expiry: datetime | None = None
    high_value_approval_state: Literal["none", "first", "second", "uncertain"] = "none"
    current_order_id: UUID | None = None
    tool_call_count: int = 0
    errors: list[str] = Field(default_factory=list)


class Metrics(BaseModel):
    mode: str = "deterministic"
    input_tokens: int = 0
    output_tokens: int = 0
    model_ms: int = 0
    elapsed_ms: int = 0
    tool_calls: int = 0


class Reply(BaseModel):
    language: str = "en"
    conversation_id: UUID
    message_id: UUID
    message: str
    intent: str
    kind: str
    data: dict[str, Any] = Field(default_factory=dict)
    errors: list[str]
    metrics: Metrics
