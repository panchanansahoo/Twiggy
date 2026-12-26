# Restaurant discovery and delivery ETA · v0.6.0

[Active cart restrictions](CART.md#versioning-and-restrictions) also narrow these reads. Missing or inconsistent declared tag counts fail closed. All four reads require one `Authorization: Bearer <token>` header. Use a [password account or an evaluation user](API.md#evaluation-contract) after [migration and seeding](../README.md#start-with-docker-compose). See the [interactive API](http://127.0.0.1:8000/docs) for full response schemas.

## Routes

| GET path | Result |
| --- | --- |
| `/api/restaurants` | Paginated `restaurants`. Each includes all `matching_dishes` passing every constraint. Venues without a match are omitted |
| `/api/restaurants/{restaurant_id}` | One venue with its original ID, city, cuisine, rating, price band, coordinates, local hours, status, distance and travel duration |
| `/api/restaurants/{restaurant_id}/menu` | `restaurant` plus paginated `dishes`. A known restaurant with no compatible dishes returns an empty page |
| `/api/dishes/{dish_id}` | One compatible dish with original IDs, rating, classification, Jain flag, spice, allergens, rupee price, exact paise, prep, travel, ETA and opening status |

Use source IDs including leading zeros. For example, `R001` and `D0001` are in Bengaluru. Malformed IDs get 422. Unknown and out-of-city IDs get 404. A direct dish lookup also returns 404 if the saved profile excludes it. A closed venue remains available for browsing, with `is_open=false`. Descriptions are untrusted, excluded from search and omitted from every projection. Render returned names as plain text.

## Query parameters

Supply filters on the restaurant list and menu. Multiple fields are combined with AND. Every dish must satisfy **all** applicable constraints itself. Within a venue, a cheap dish and a different highly rated dish cannot combine to satisfy a price cap and a dish rating floor.

| Name | Interpretation |
| --- | --- |
| `city` | Case-insensitive catalog name. Defaults to the profile city. Another supported city yields `CITY_MISMATCH`. Unknown city returns 422 |
| `restaurant_name`, `dish_name`, `cuisine` | Normalized literal substring on the specified field |
| `query` | Normalized substring in the restaurant name, cuisine or candidate dish name |
| `diet` | Additional diet restriction. `veg` permits vegetarian items, `jain` requires both veg and the Jain flag, `eggetarian` permits veg or egg, `nonveg` permits all three known classes. Intersect with the stored diet |
| `vegetarian`, `jain_friendly` | Exact boolean filters for veg classification and Jain flag. Omit a flag to leave it unconstrained |
| `exclude_allergens` | Repeat the parameter or separate tags with commas. Union with profile exclusions. Accepts the [profile vocabulary and aliases](API.md#supported-profiles-and-default-locations) |
| `min_rating` | Inclusive restaurant floor on restaurant search, inclusive dish floor on menu search. Range 0–5 |
| `min_dish_rating` | Inclusive dish floor on either list. Both rating filters can be applied together |
| `min_price`, `max_price` | Inclusive rupees with at most two decimal places. Exact integer paise comparisons. A profile budget is an additional hard per-item cap even if zero |
| `max_eta` | Inclusive whole minutes. Requires an open venue and known delivery coordinates |
| `spice_level`, `min_spice_level`, `max_spice_level` | Exact and inclusive bounds, integers 0–5 including the snapshot's zero values |
| `availability` | Exact boolean match on the stored restaurant `is_open` flag, exposed as `available`. The v1 dataset has no dish stock. A local disabled dish is always excluded |
| `open_now` | Exact boolean match on effective `is_open`, including the local schedule. Omit to browse open and closed venues |
| `sort` | `recommended` (default), `rating_desc`, `price_asc`, `price_desc`, `eta_asc` or `name_asc` |
| `page`, `page_size` | One-based page number, default 1. Page size defaults to 20 and accepts 1–50 |

Invalid bounds, unsupported tags, unknown filter names, repeated scalar parameters and any query parameters on individual resource reads return 422. Clients cannot supply another user's address, coordinates or clock. Names undergo Unicode normalization, case folding, punctuation and space normalization, and a small [alias map](../apps/backend/app/services/search_terms.py). Examples include `dosai`, `biriyani`, `idly sambhar`, `southindian` and `sea food`. Names never determine dietary eligibility.

### Example requests

With a Bengaluru bearer, use the following paths with the authorization header. The first two examples show the distinction between filtering a venue and filtering a specific menu.

```http
GET /api/restaurants?city=Bengaluru&cuisine=south_indian&dish_name=dosai&vegetarian=true&exclude_allergens=peanuts&max_price=350&min_dish_rating=4&sort=price_asc
GET /api/restaurants/R001/menu?jain_friendly=true&max_eta=45&open_now=true&page=1&page_size=5
GET /api/restaurants/R001
GET /api/dishes/D0001
```

## Ranking and no matches

1. Load the authenticated profile and its default address in the same city. Read the corresponding PostgreSQL catalog, grouping **all** allergens per dish before applying exclusions. The v1 city partition has 20 restaurants and 500 dishes. The service evaluates and ranks this bounded set in memory. It reads no source files at request time.
2. Exclude conflicting profiles, allergens, over-budget items and failed filters. No fallback widens these limits. Unknown diet classes, contradictory Jain metadata and unknown allergen codes fail closed. The cart service additionally checks the full quantity and fees on every proposed edit.
3. Recommended venues sort open first, higher venue rating next, then ascending venue source ID. Recommended dishes sort by higher dish rating, shorter ETA, lower price and ascending dish source ID. Missing ETAs sort last among equal ratings.
4. Explicit sorts use the requested key first and preserve recommended order for ties. Venue price and ETA sorts use the cheapest, most expensive or quickest **matching** dish as appropriate. Unknown ETAs sort last. Name sorting is case-insensitive. Pagination follows ranking. Results are stable for the same catalog, profile and opening status.

Both collections include `page`, `page_size`, `total`, `total_pages` and `no_match_reasons`. An empty result uses HTTP 200. Reasons include a code and count of first failures at the corresponding stage. For example, `{"code":"MISSING_LOCATION","count":3}` means three otherwise matching dishes could not be timed. A page beyond the last page has an empty array and no reasons when the total is positive.

| Stage | Possible codes |
| --- | --- |
| City or venue | `CITY_MISMATCH`, `NO_RESTAURANT_MATCH`, `AVAILABILITY`, `OPEN_HOURS`, `RATING`, `EMPTY_MENU` |
| Candidate dish | `NO_DISH_MATCH`, `DIET`, `ALLERGEN`, `SAFETY_INFORMATION_MISSING`, `BUDGET`, `PRICE`, `SPICE`, `RATING`, `MISSING_LOCATION`, `ETA` |

## Delivery and opening hours

The [source README](../twiggy_genie_v1/README.md) specifies prep plus travel. It supplies no road network or delivery speed. Estimate straight-line distance from the restaurant to the owner's current default address with the Haversine formula. Let φ be latitude, λ longitude, both in radians, and R = 6,371.0088 km.

```text
a = sin²(Δφ / 2) + cos(φ₁) × cos(φ₂) × sin²(Δλ / 2)
distance_km = 2 × R × asin(sqrt(clamp(a, 0, 1)))
travel_minutes = ceil(60 × distance_km / TRAVEL_SPEED_KMH)
eta_minutes = prep_minutes + travel_minutes
```

`TRAVEL_SPEED_KMH` defaults to 20 and accepts whole values 1–120. This configurable assumption represents effective travel speed. There is no random delay, traffic feed, delivery guarantee or service-radius assumption. Only the displayed distance rounds to three decimals. Travel uses full precision, including zero at the same point.

Missing coordinates yield `location_status=missing_coordinates` and null distance, travel and ETA. An open dish has `eta_status=estimated` or `missing_coordinates`. A closed venue has `eta_status=closed` and null ETA even if travel can be calculated. Evaluation profiles start with a [synthetic default location](API.md#supported-profiles-and-default-locations).

The [shared database rule](../apps/backend/alembic/versions/0003_restaurant_hours.py) takes one server instant for the entire search and converts it to the restaurant city's time zone. The catalog uses `Asia/Kolkata`. The availability flag must be true and local time must lie in the opening interval, inclusive at opening and exclusive at closing. For `18:00–02:00` the rule accepts times at or after 18:00 or before 02:00.

Any insertion into `orders` or reassignment of its restaurant locks the venue and city rows and checks the same rule against the database clock. [Checkout](CHECKOUT.md) also revalidates the cart and the independent `dishes.is_available` flag. Disabled dishes are ineligible for discovery.
