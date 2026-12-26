"""Stable denial codes. Only static messages and server-calculated amounts leave the service."""

from enum import StrEnum


class Code(StrEnum):
    DIET_VIOLATION = "DIET_VIOLATION"
    ALLERGEN_CONFLICT = "ALLERGEN_CONFLICT"
    SAFETY_INFORMATION_MISSING = "SAFETY_INFORMATION_MISSING"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    DEFAULT_BUDGET_APPROVAL_REQUIRED = "DEFAULT_BUDGET_APPROVAL_REQUIRED"
    RESTAURANT_CLOSED = "RESTAURANT_CLOSED"
    RESTAURANT_CONFLICT = "RESTAURANT_CONFLICT"
    INVALID_QUANTITY = "INVALID_QUANTITY"
    CART_VERSION_CONFLICT = "CART_VERSION_CONFLICT"
    NOT_FOUND = "NOT_FOUND"
    ORDER_NOT_CANCELLABLE = "ORDER_NOT_CANCELLABLE"
    INVALID_TRANSITION = "INVALID_TRANSITION"
    ETA_EXCEEDED = "ETA_EXCEEDED"
    EMPTY_CART = "EMPTY_CART"
    LOCATION_REQUIRED = "LOCATION_REQUIRED"
    INVALID_CONFIRMATION = "INVALID_CONFIRMATION"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    CONFIRMATION_REUSED = "CONFIRMATION_REUSED"
    CONFIRMATION_STALE = "CONFIRMATION_STALE"
    CHALLENGE_EXPIRED = "CHALLENGE_EXPIRED"
    INVALID_CHALLENGE = "INVALID_CHALLENGE"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    DISH_UNAVAILABLE = "DISH_UNAVAILABLE"
    ADDITIONAL_APPROVAL_REQUIRED = "ADDITIONAL_APPROVAL_REQUIRED"
    INVALID_APPROVAL = "INVALID_APPROVAL"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    HOST_REQUIRED = "HOST_REQUIRED"
    ITEM_NOT_OWNED = "ITEM_NOT_OWNED"
    GROUP_LOCKED = "GROUP_LOCKED"
    GROUP_NOT_LOCKED = "GROUP_NOT_LOCKED"
    GROUP_CLOSED = "GROUP_CLOSED"
    INVITE_INVALID = "INVITE_INVALID"
    INVITE_EXPIRED = "INVITE_EXPIRED"
    INVITE_REVOKED = "INVITE_REVOKED"
    INVITE_EXHAUSTED = "INVITE_EXHAUSTED"
    CITY_MISMATCH = "CITY_MISMATCH"


class Denied(Exception):
    def __init__(self, code: Code, **details: int):
        super().__init__(code.value)
        self.code = code
        self.details = details
        self.status = 409
        if code in (Code.NOT_FOUND, Code.INVITE_INVALID):
            self.status = 404
        elif code in (Code.INVALID_QUANTITY, Code.VALIDATION_ERROR):
            self.status = 422
        elif code in (Code.INVALID_APPROVAL, Code.HOST_REQUIRED, Code.ITEM_NOT_OWNED):
            self.status = 403

    def public(self) -> dict[str, object]:
        message = self.code.replace("_", " ").capitalize()
        if self.code == Code.DEFAULT_BUDGET_APPROVAL_REQUIRED:
            message = "This total exceeds your default budget. Approve this exact total?"
        return {"code": self.code.value, "message": message, "details": self.details}
