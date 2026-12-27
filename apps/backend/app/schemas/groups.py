"""Typed REST contracts for collaborative group ordering."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr, model_validator

from app.core.preferences import allergen
from app.guardrails.budget import MAX_PAISE
from app.guardrails.errors import Code
from app.schemas.cart import CartRestaurant
from app.schemas.identity import Input
from app.schemas.orders import Destination, Venue

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
MAX_BUDGET = 92_233_720_368_547_758
GroupVersion = Annotated[int, Field(ge=1, le=2_147_483_647, strict=True)]
GroupAllergen = Annotated[str, Field(max_length=64)]


def _clean_allergens(value: list[str]) -> list[str]:
    return sorted({allergen(item) for item in value})


class GroupCreate(Input):
    title: str = Field(default="Group order", min_length=1, max_length=120)
    shared_diet: Diet | None = None
    shared_allergens: list[GroupAllergen] = Field(default_factory=list, max_length=20)
    order_budget: int | None = Field(default=None, ge=0, le=MAX_BUDGET, strict=True)

    @model_validator(mode="after")
    def normalize(self) -> "GroupCreate":
        self.title = self.title.strip() or "Group order"
        self.shared_allergens = _clean_allergens(self.shared_allergens)
        return self


class GroupUpdate(Input):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    shared_diet: Diet | None = None
    shared_allergens: list[GroupAllergen] | None = Field(default=None, max_length=20)
    order_budget: int | None = Field(default=None, ge=0, le=MAX_BUDGET, strict=True)
    expected_version: GroupVersion | None = None

    @model_validator(mode="after")
    def normalize(self) -> "GroupUpdate":
        if self.title is not None:
            self.title = self.title.strip()
            if not self.title:
                raise ValueError("Title cannot be empty")
        if self.shared_allergens is not None:
            self.shared_allergens = _clean_allergens(self.shared_allergens)
        return self


class GroupRestaurantSelect(Input):
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    clear_items: bool = False
    expected_version: GroupVersion | None = None


class InviteCreate(Input):
    expires_in_seconds: int = Field(default=3600, ge=60, le=86400, strict=True)
    max_uses: int | None = Field(default=None, ge=1, le=100, strict=True)


class InviteJoin(Input):
    token: SecretStr = Field(min_length=16, max_length=256)


class GroupItemAdd(Input):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: int = Field(default=1, ge=1, le=99, strict=True)
    expected_version: GroupVersion | None = None


class GroupItemUpdate(Input):
    quantity: int = Field(ge=1, le=99, strict=True)
    expected_version: GroupVersion | None = None


class GroupVersionRequest(Input):
    expected_version: GroupVersion | None = None


class GroupPreviewRequest(Input):
    expected_version: GroupVersion | None = None


class GroupPlacement(Input):
    confirmation_id: SecretStr = Field(min_length=16, max_length=256)
    action: Literal["approve", "decline"] = "approve"
    challenge_id: SecretStr | None = Field(default=None, min_length=16, max_length=256)
    approved_total_paise: int | None = Field(default=None, ge=1, le=MAX_PAISE, strict=True)

    @model_validator(mode="after")
    def paired_challenge(self) -> "GroupPlacement":
        if (self.challenge_id is None) != (self.approved_total_paise is None):
            raise ValueError("challenge_id and approved_total_paise must be provided together")
        if self.action == "decline" and self.challenge_id is not None:
            raise ValueError("Declining cannot include a high-value challenge")
        return self


class GroupMemberView(BaseModel):
    member_id: UUID
    user_id: UUID
    display_name: str
    role: Literal["host", "participant"]
    is_me: bool
    item_count: int
    subtotal_paise: int
    subtotal: int | Decimal
    all_items_compatible: bool


class GroupItemView(BaseModel):
    id: UUID
    dish_id: str
    name: str
    quantity: int
    unit_price_paise: int
    line_total_paise: int
    prep_minutes: int
    allergens: list[str] | None
    owner_member_id: UUID
    owner_user_id: UUID
    owner_name: str
    is_mine: bool


class GroupInviteView(BaseModel):
    invite_id: UUID
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    max_uses: int | None
    use_count: int
    active: bool


class GroupInviteCreated(GroupInviteView):
    token: str


class SharedSafetyView(BaseModel):
    verified_for_all_members: bool
    note: str
    shared_diet: str | None
    shared_allergens: list[str]


class GroupSummary(BaseModel):
    group_id: UUID
    title: str
    status: Literal["open", "locked", "ordered", "closed"]
    role: Literal["host", "participant"]
    version: int
    restaurant: CartRestaurant | None
    member_count: int
    total_paise: int
    total: int | Decimal
    placed_order_id: UUID | None
    created_at: datetime


class GroupView(BaseModel):
    group_id: UUID
    title: str
    city: str
    status: Literal["open", "locked", "ordered", "closed"]
    role: Literal["host", "participant"]
    version: int
    restaurant: CartRestaurant | None
    members: list[GroupMemberView]
    items: list[GroupItemView]
    subtotal_paise: int
    fees_paise: int
    total_paise: int
    subtotal: int | Decimal
    fees: int | Decimal
    total: int | Decimal
    order_budget_paise: int | None
    eta_minutes: int | None
    required_approvals: int
    shared_safety: SharedSafetyView
    violations: list[Code]
    has_active_confirmation: bool
    confirmation_expires_at: datetime | None
    placed_order_id: UUID | None
    locked_at: datetime | None
    closed_at: datetime | None
    invites: list[GroupInviteView] = Field(default_factory=list)


class GroupPreview(BaseModel):
    group_id: UUID
    group_version: int
    restaurant: Venue
    items: list[GroupItemView]
    members: list[GroupMemberView]
    subtotal_paise: int
    fees_paise: int
    total_paise: int
    subtotal: int | Decimal
    fees: int | Decimal
    total: int | Decimal
    delivery_address: Destination
    eta_minutes: int
    requires_additional_confirmation: bool
    shared_safety: SharedSafetyView
    warnings: list[str]
    confirmation_id: str = Field(repr=False)
    expires_at: datetime
    estimated_delivery_time: datetime
