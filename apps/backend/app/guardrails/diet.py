"""Positive eligibility checks shared by catalog reads and future commerce writes."""

from app.core.preferences import DIETS
from app.guardrails.errors import Code, Denied


def accepts(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    if (
        diet not in DIETS
        or veg_type not in ("veg", "egg", "nonveg")
        or type(jain_friendly) is not bool
    ):
        return False
    if jain_friendly and veg_type != "veg":
        return False
    if diet == "jain":
        return veg_type == "veg" and jain_friendly
    if diet == "veg":
        return veg_type == "veg"
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    return diet == "nonveg"


# The permitted sets are nested. The first applicable restriction is the tightest.
def strictest(*diets: str | None) -> str:
    if any(d is not None and d not in DIETS for d in diets):
        raise Denied(Code.SAFETY_INFORMATION_MISSING)
    return next((d for d in ("jain", "veg", "eggetarian", "nonveg") if d in diets), "nonveg")
