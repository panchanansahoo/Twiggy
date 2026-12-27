"""Cart commands contain no owner, calculated price or checkout authorization fields."""

from decimal import Decimal
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr, computed_field, field_validator, model_validator

from app.core.preferences import rupees
from app.guardrails.budget import MAX_PAISE, MAX_QUANTITY
from app.guardrails.errors import Code
from app.schemas.identity import Budget, DietCode, Input, Tags

Version = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]
Quantity = Annotated[int, Field(strict=True, ge=1, le=MAX_QUANTITY)]
SourceId = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]


class Conditions(Input):
    expected_version: Version | None = None
    order_budget: Budget | None = None
    additional_allergens: Tags = Field(default_factory=list)
    additional_diet: DietCode | None = None


class AddItem(Conditions):
    dish_id: SourceId
    quantity: Quantity = 1


class DefaultApproval(Input):
    current_password: SecretStr = Field(min_length=1, max_length=128)
    total_paise: int = Field(strict=True, ge=1, le=MAX_PAISE)


class AccountAdd(AddItem):
    default_approval: DefaultApproval | None = None


class ChangeItem(Conditions):
    dish_id: SourceId | None = None
    quantity: Quantity | None = None
    default_approval: DefaultApproval | None = None

    @field_validator("quantity")
    @classmethod
    def non_null_quantity(cls, value: int | None) -> int:
        if value is None:
            raise ValueError("quantity cannot be null")
        return value

    @model_validator(mode="after")
    def require_change(self) -> Self:
        if self.dish_id is None and self.quantity is None:
            raise ValueError("supply a new dish or quantity")
        if any(getattr(self, k) is None for k in self.model_fields_set & {"dish_id", "quantity"}):
            raise ValueError("invalid replacement")
        return self


class LineView(BaseModel):
    id: UUID
    dish_id: str
    name: str
    quantity: int
    unit_price_paise: int
    line_total_paise: int
    prep_minutes: int
    allergens: list[str] | None


class CartRestaurant(BaseModel):
    id: str
    name: str


class CartView(BaseModel):
    cart_id: UUID | None
    restaurant: CartRestaurant | None
    version: int
    restaurant_id: str | None
    items: list[LineView]
    subtotal_paise: int
    fees_paise: int
    total_paise: int
    profile_budget_paise: int | None
    order_budget_paise: int | None
    effective_diet: str
    excluded_allergens: list[str]
    eta_minutes: int | None
    required_approvals: int
    violations: list[Code]

    @computed_field
    def cart_version(self) -> int:
        return self.version

    @computed_field
    def warnings(self) -> list[str]:
        messages = [code.value for code in self.violations]
        if self.items:
            messages.append("The menu does not certify protection against cross-contact.")
            if self.eta_minutes is None and Code.RESTAURANT_CLOSED not in self.violations:
                messages.append("Delivery coordinates are required for checkout.")
        if self.required_approvals == 2:
            messages.append("Orders over ₹2,000 need a second approval.")
        return messages

    @computed_field
    def subtotal(self) -> int | Decimal:
        return rupees(self.subtotal_paise)

    @computed_field
    def fees(self) -> int | Decimal:
        return rupees(self.fees_paise)

    @computed_field
    def total(self) -> int | Decimal:
        return rupees(self.total_paise)

    @computed_field
    def requires_additional_approval(self) -> bool:
        return self.required_approvals == 2
