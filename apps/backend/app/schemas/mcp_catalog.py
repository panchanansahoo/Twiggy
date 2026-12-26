from app.schemas.discovery import DishView, Reason, RestaurantView
from app.schemas.identity import Input


class Dish(DishView):
    dish_id: str
    veg: bool
    available: bool
    eligible: bool


class Venue(RestaurantView):
    restaurant_id: str


class Match(Venue):
    matching_dishes: list[Dish]


class Page(Input):
    total: int
    limit: int
    offset: int
    no_match_reasons: list[Reason]


class SearchResult(Page):
    restaurants: list[Match]


class MenuResult(Page):
    restaurant: Venue
    dishes: list[Dish]
