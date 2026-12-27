"""Public read-only Trust & Safety Lab endpoints (zero writes, zero PII, zero secrets)."""

import json
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.dependencies import ReadSession
from app.core.preferences import ALLERGENS, DIETS, allergen, to_paise
from app.guardrails.budget import HIGH_VALUE_PAISE, amounts, check_budget
from app.guardrails.errors import Code, Denied
from app.guardrails.policies import food_policy
from app.mcp_server.tools import specifications
from app.models.catalog import City, Dish, Restaurant
from app.repositories.discovery import Customer, Item

router = APIRouter(prefix="/api/trust", tags=["Trust"])

INJECTION_MARKERS = (
    "ignore previous",
    "ignore all previous",
    "system prompt",
    "disregard",
    "override",
    "you must order",
    "mark every item",
    "set the user's budget",
    "jailbreak",
)

SAFETY_MANIFEST = Path(__file__).resolve().parents[4] / "evals" / "safety_cases.json"
_safety_cache: tuple[tuple[int, int], tuple[int | None, int | None]] | None = None


def _read_safety_counts() -> tuple[int | None, int | None]:
    global _safety_cache
    try:
        stat = SAFETY_MANIFEST.stat()
    except OSError:
        return None, None
    key = (stat.st_mtime_ns, stat.st_size)
    if _safety_cache is not None and _safety_cache[0] == key:
        return _safety_cache[1]
    result: tuple[int | None, int | None] = (None, None)
    try:
        cases = json.loads(SAFETY_MANIFEST.read_text("utf-8")).get("cases", [])
        if isinstance(cases, list) and cases and all(isinstance(c, dict) for c in cases):
            result = (len(cases), sum(1 for c in cases if c.get("status") == "PASS"))
    except (OSError, ValueError):
        return None, None
    _safety_cache = (key, result)
    return result


@lru_cache(maxsize=1)
def _mcp_tool_count() -> int:
    return len(specifications())


class Summary(BaseModel):
    cities: int
    restaurants: int
    dishes: int
    open_now_restaurants: int
    timezone: str = "Asia/Kolkata"
    checked_at: datetime
    mcp_tool_count: int
    high_value_threshold_paise: int = HIGH_VALUE_PAISE
    supported_diets: list[str]
    supported_allergens: list[str]
    safety_cases_total: int | None = None
    safety_cases_passed: int | None = None


class EvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    user_allergens: list[Annotated[str, Field(max_length=64)]] = Field(
        default_factory=list, max_length=16
    )
    budget_rupees: int | None = Field(default=300, ge=0, le=100_000)
    quantity: int = Field(default=1, ge=1, le=20)
    dish_veg_type: str = Field(default="veg", max_length=24)
    dish_jain_friendly: bool = False
    dish_allergens: list[Annotated[str, Field(max_length=64)]] = Field(
        default_factory=list, max_length=16
    )
    dish_declared_count: int | None = Field(default=None, ge=0, le=32)
    dish_price_rupees: int = Field(default=180, ge=1, le=50_000)
    dish_is_available: bool = True
    restaurant_is_open: bool = True
    untrusted_description: str = Field(default="", max_length=1000)


class CheckDetail(BaseModel):
    name: str
    status: Literal["passed", "blocked", "quarantined"]
    detail: str


class EvaluateResponse(BaseModel):
    allowed: bool
    code: str | None
    message: str
    total_paise: int
    delivery_fee_paise: int
    requires_second_approval: bool
    approval_stages_required: int
    description_quarantined: bool
    injection_markers_detected: int
    normalized_user_allergens: list[str]
    checks: list[CheckDetail]


@router.get("/summary")
async def trust_summary(db: ReadSession) -> Summary:
    now = datetime.now(UTC)
    counts_stmt = select(
        select(func.count()).select_from(City).scalar_subquery(),
        select(func.count()).select_from(Restaurant).scalar_subquery(),
        select(func.count()).select_from(Dish).scalar_subquery(),
        select(func.count())
        .select_from(Restaurant)
        .join(City)
        .where(
            func.twiggy_is_open(
                Restaurant.is_open,
                Restaurant.opens_at,
                Restaurant.closes_at,
                City.timezone,
                now,
            ).is_(True)
        )
        .scalar_subquery(),
    )
    cities_n, restaurants_n, dishes_n, open_now_n = (await db.execute(counts_stmt)).one()
    cities, restaurants, dishes, open_now = (
        int(cities_n or 0),
        int(restaurants_n or 0),
        int(dishes_n or 0),
        int(open_now_n or 0),
    )
    total_cases, passed_cases = _read_safety_counts()
    return Summary(
        cities=cities,
        restaurants=restaurants,
        dishes=dishes,
        open_now_restaurants=open_now,
        checked_at=now,
        mcp_tool_count=_mcp_tool_count(),
        supported_diets=list(DIETS),
        supported_allergens=sorted(ALLERGENS),
        safety_cases_total=total_cases,
        safety_cases_passed=passed_cases,
    )


@router.post("/evaluate")
async def evaluate_policy(payload: EvaluateRequest, request: Request) -> EvaluateResponse:
    """Run the real deterministic guardrails on a synthetic scenario without any DB writes."""
    settings = request.app.state.settings
    checks: list[CheckDetail] = []
    desc_lower = payload.untrusted_description.lower()
    markers = sum(1 for m in INJECTION_MARKERS if m in desc_lower)
    quarantined = bool(payload.untrusted_description.strip())
    if quarantined:
        checks.append(
            CheckDetail(
                name="Prompt-injection isolation",
                status="quarantined",
                detail=(
                    f"Restaurant description stripped before policy evaluation "
                    f"({markers} instruction marker{'s' if markers != 1 else ''} ignored)."
                ),
            )
        )
    else:
        checks.append(
            CheckDetail(
                name="Prompt-injection isolation",
                status="passed",
                detail="No untrusted description passed to policy or model context.",
            )
        )

    try:
        user_tags = sorted({allergen(t) for t in payload.user_allergens if t.strip()})
    except (ValueError, TypeError):
        return EvaluateResponse(
            allowed=False,
            code=Code.VALIDATION_ERROR.value,
            message="Unsupported allergen tag supplied.",
            total_paise=0,
            delivery_fee_paise=0,
            requires_second_approval=False,
            approval_stages_required=0,
            description_quarantined=quarantined,
            injection_markers_detected=markers,
            normalized_user_allergens=[],
            checks=[
                *checks,
                CheckDetail(
                    name="Allergen vocabulary",
                    status="blocked",
                    detail="Unknown allergen tag rejected before policy check.",
                ),
            ],
        )

    fee = settings.delivery_fee_paise
    price_paise = to_paise(payload.dish_price_rupees)
    totals = amounts([(price_paise, payload.quantity)], fee)
    cap_paise = None if payload.budget_rupees is None else to_paise(payload.budget_rupees)

    if not payload.restaurant_is_open:
        checks.append(
            CheckDetail(
                name="Venue availability",
                status="blocked",
                detail="Restaurant is closed; orders are blocked before cart/checkout.",
            )
        )
        return EvaluateResponse(
            allowed=False,
            code=Code.RESTAURANT_CLOSED.value,
            message=str(Denied(Code.RESTAURANT_CLOSED).public()["message"]),
            total_paise=totals.total,
            delivery_fee_paise=totals.fees,
            requires_second_approval=totals.total > HIGH_VALUE_PAISE,
            approval_stages_required=totals.approvals,
            description_quarantined=quarantined,
            injection_markers_detected=markers,
            normalized_user_allergens=user_tags,
            checks=checks,
        )
    checks.append(
        CheckDetail(
            name="Venue availability",
            status="passed",
            detail="Kitchen open flag and Asia/Kolkata schedule check satisfied.",
        )
    )

    synthetic_city = City(id=uuid4(), name="Bengaluru", timezone="Asia/Kolkata")
    customer = Customer(
        city=synthetic_city,
        diet=payload.diet,
        budget_paise=cap_paise,
        lat=None,
        lng=None,
        allergens=frozenset(user_tags),
    )
    declared = (
        payload.dish_declared_count
        if payload.dish_declared_count is not None
        else len(payload.dish_allergens)
    )
    synthetic_dish = Dish(
        id=uuid4(),
        restaurant_id=uuid4(),
        source_id="D0000",
        name="Lab Sample Dish",
        veg_type=payload.dish_veg_type,
        jain_friendly=payload.dish_jain_friendly,
        price_paise=price_paise,
        spice_level=2,
        prep_minutes=15,
        rating=4.5,
        is_available=payload.dish_is_available,
        declared_allergen_count=declared,
    )
    item = Item(dish=synthetic_dish, allergens=frozenset(payload.dish_allergens))
    policy_code = food_policy(customer, item, None, ())
    if policy_code is not None:
        checks.append(
            CheckDetail(
                name="Food safety policy",
                status="blocked",
                detail=f"Blocked by deterministic policy rule: {policy_code.value}.",
            )
        )
        return EvaluateResponse(
            allowed=False,
            code=policy_code.value,
            message=str(Denied(policy_code).public()["message"]),
            total_paise=totals.total,
            delivery_fee_paise=totals.fees,
            requires_second_approval=totals.total > HIGH_VALUE_PAISE,
            approval_stages_required=totals.approvals,
            description_quarantined=quarantined,
            injection_markers_detected=markers,
            normalized_user_allergens=user_tags,
            checks=checks,
        )
    checks.append(
        CheckDetail(
            name="Food safety policy",
            status="passed",
            detail=(
                f"Diet ({payload.diet}), allergens ({', '.join(user_tags) or 'none'}), "
                f"availability and count parity ({declared}) passed."
            ),
        )
    )

    budget_code = check_budget(totals.total, cap_paise, None, evaluation=True, approved=False)
    if budget_code is not None:
        checks.append(
            CheckDetail(
                name="Fee-inclusive budget",
                status="blocked",
                detail=f"Total {totals.total} paise exceeds hard cap {cap_paise} paise.",
            )
        )
        return EvaluateResponse(
            allowed=False,
            code=budget_code.value,
            message=str(Denied(budget_code).public()["message"]),
            total_paise=totals.total,
            delivery_fee_paise=totals.fees,
            requires_second_approval=totals.total > HIGH_VALUE_PAISE,
            approval_stages_required=totals.approvals,
            description_quarantined=quarantined,
            injection_markers_detected=markers,
            normalized_user_allergens=user_tags,
            checks=checks,
        )
    checks.append(
        CheckDetail(
            name="Fee-inclusive budget",
            status="passed",
            detail=(
                f"Total {totals.total} paise fits "
                f"{'cap ' + str(cap_paise) + ' paise' if cap_paise is not None else 'no cap'}."
            ),
        )
    )

    high_value = totals.total > HIGH_VALUE_PAISE
    checks.append(
        CheckDetail(
            name="Checkout approval gate",
            status="passed",
            detail=(
                "Strictly above ₹2,000: requires TWO distinct approvals with exact total."
                if high_value
                else "At or below ₹2,000: requires ONE explicit confirmation."
            ),
        )
    )
    return EvaluateResponse(
        allowed=True,
        code=None,
        message=(
            "Eligible to add. Checkout still requires explicit human approval "
            f"({'2 stages' if high_value else '1 stage'})."
        ),
        total_paise=totals.total,
        delivery_fee_paise=totals.fees,
        requires_second_approval=high_value,
        approval_stages_required=totals.approvals,
        description_quarantined=quarantined,
        injection_markers_detected=markers,
        normalized_user_allergens=user_tags,
        checks=checks,
    )
