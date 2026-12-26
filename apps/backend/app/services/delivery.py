"""Deterministic straight-line travel estimates for a single restaurant."""

from dataclasses import dataclass
from decimal import Decimal
from math import asin, ceil, cos, radians, sin, sqrt

EARTH_RADIUS_KM = 6371.0088


@dataclass(frozen=True)
class Travel:
    distance_km: float
    minutes: int


def estimate_travel(
    lat: Decimal,
    lng: Decimal,
    customer_lat: Decimal | None,
    customer_lng: Decimal | None,
    speed_kmh: int,
    *,
    road_factor: float = 1.0,
    buffer_minutes: int = 0,
) -> Travel | None:
    if customer_lat is None or customer_lng is None:
        return None
    start, end = radians(lat), radians(customer_lat)
    a = (
        sin((end - start) / 2) ** 2
        + cos(start) * cos(end) * sin(radians(customer_lng - lng) / 2) ** 2
    )
    km = 2 * EARTH_RADIUS_KM * asin(sqrt(min(1.0, max(0.0, a))))
    routed_km = km * road_factor
    return Travel(round(routed_km, 3), ceil(routed_km * 60 / speed_kmh) + buffer_minutes)
