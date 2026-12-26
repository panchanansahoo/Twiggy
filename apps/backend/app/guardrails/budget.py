from collections.abc import Iterable
from dataclasses import dataclass

from app.guardrails.errors import Code, Denied

HIGH_VALUE_PAISE = 200_000
MAX_PAISE = 2**63 - 1
MAX_QUANTITY = 2**31 - 1


def quantity(value: int) -> int:
    if type(value) is not int or not 1 <= value <= MAX_QUANTITY:
        raise Denied(Code.INVALID_QUANTITY)
    return value


@dataclass(frozen=True)
class Amounts:
    subtotal: int
    fees: int
    total: int

    @property
    def approvals(self) -> int:
        return 2 if self.total > HIGH_VALUE_PAISE else int(self.total > 0)


def amounts(lines: Iterable[tuple[int, int]], delivery_fee: int) -> Amounts:
    subtotal = sum(price * quantity(count) for price, count in lines)
    fees = delivery_fee if subtotal else 0
    total = subtotal + fees
    if total > MAX_PAISE:
        raise Denied(Code.BUDGET_EXCEEDED)
    return Amounts(subtotal, fees, total)


def check_budget(
    total: int, profile: int | None, explicit: int | None, *, evaluation: bool, approved: bool
) -> Code | None:
    if explicit is not None and total > explicit:
        return Code.BUDGET_EXCEEDED
    if profile is not None and total > profile:
        if evaluation:
            return Code.BUDGET_EXCEEDED
        if not approved:
            return Code.DEFAULT_BUDGET_APPROVAL_REQUIRED
    return None
