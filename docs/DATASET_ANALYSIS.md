# Dataset audit · Twiggy Genie v1

**Phase 0 · 24 December 2026**

All counts below come from the supplied files. They describe this snapshot. Only constraints explicitly attributed to the brief or [dataset README](../twiggy_genie_v1/README.md) are assessment requirements.

## Provenance and safe extraction

The workspace already held the six extracted files under `twiggy_genie_v1/`. The matching local download, `1797832421911-twiggy_genie_v1.zip`, was available in Downloads. No source URL was supplied. The audit used that download without another network transfer or changes to the supplied directory.

The 87,361-byte ZIP has SHA-256 `c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f`. Before extraction, the audit checked the exact six original paths against an allowlist under `twiggy_genie_v1/`, including their count and uniqueness. It accepted only regular, unencrypted files below 1 MB each and 2 MB combined. It mapped names to fixed basenames in a fresh temporary directory, checked containment, used bounded reads and exclusive writes, checked lengths and CRCs, then compared every byte with the workspace. All six matched. The temporary copy was removed. No dataset instructions were executed. These hashes identify the local snapshot. No publisher checksum was supplied to establish origin.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| [README.md](../twiggy_genie_v1/README.md) | 1,438 | `15ee2593a9cf02bf73914b46c2cd5a4428fb03dbbb85daa2b59443a3c3c320b2` |
| [restaurants.json](../twiggy_genie_v1/restaurants.json) | 35,463 | `4b5456c2fc5d90e8f641a93bf0ed376503597e3eab25f3b7b5b1142235eaed08` |
| [restaurants.csv](../twiggy_genie_v1/restaurants.csv) | 16,460 | `49dd90a100c5cab710b88e5e828d7276fa050f7d9f3ebf842f0caca1d6814dd8` |
| [dishes.json](../twiggy_genie_v1/dishes.json) | 720,446 | `c83e1dea36bc499cc46e5b01205694a7c3315d16720ab6caea08b3ed15b15c23` |
| [dishes.csv](../twiggy_genie_v1/dishes.csv) | 191,365 | `ed8fe10bc0f576be5444e81fe093d5c9e68ee53c09640669550bb54640b92f95` |
| [intents.json](../twiggy_genie_v1/intents.json) | 8,788 | `9135aee90a94cc974c912253203610d96d07e3c94f9afa4b1b42bd012df0a2bc` |
| **Total** | **973,960** | |

## Integrity and relationships

Each UTF-8 JSON file contains an array of objects. No duplicate JSON keys, missing top-level fields, nulls, blank strings, padded strings or duplicate primary IDs were found. Both CSV headers matched their JSON keys. All **31,320 cells** matched by row after parsing numbers, explicit `True` and `False`, and ordered semicolon-delimited allergen lists. The only empty CSV cells are 875 dish allergen fields, all equivalent to `[]`. There is no intent CSV.

- All 120 string restaurant IDs run from `R001` through `R120`. Preserve leading zeros.
- All 3,000 string dish IDs run from `D0001` through `D3000`. Every `restaurant_id` joins to one restaurant. Each restaurant has 25 dishes, including the nine marked closed. Dish city and cuisine come from this join.
- All 40 integer intent IDs run from 1 through 40. Profiles join by city value only. There are no user IDs, restaurant IDs, dish IDs, addresses or order records in the intents. Keep `expect` outside the production catalog and model context.

## Restaurants

| JSON field | Observed type | Evidence |
| --- | --- | --- |
| `id` | string | Unique four-character key |
| `name` | string | 120 distinct, 10–19 characters |
| `city` | string | Six spellings below, 20 rows each |
| `cuisine` | string | South Indian 18, Chinese 15, Street Food 15, Healthy 15, North Indian 15, Seafood 15, Biryani 14, Desserts 13 |
| `description` | string | 40 distinct, 41–177 characters, eight suspicious rows |
| `lat` | number | 12.90040–28.68876 |
| `lng` | number | 72.80325–80.34771 |
| `rating` | number | 3.2–4.8 |
| `open_hours` | string | `10:00-23:00` × 108, `18:00-02:00` × 12 |
| `is_open` | boolean | 111 true, 9 false |
| `price_band` | integer | 1 × 29, 2 × 56, 3 × 35. README permits 4, absent here |

| City | Open flag true | Overnight | Dishes at flagged-open venues | Intents | Observed latitude | Observed longitude |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| Bengaluru | 18 | 0 | 450 | 8 | 12.90040–13.04252 | 77.51566–77.65974 |
| Mumbai | 18 | 4 | 450 | 7 | 19.00100–19.14044 | 72.80325–72.95595 |
| Delhi | 18 | 0 | 450 | 7 | 28.54758–28.68876 | 77.13327–77.28208 |
| Hyderabad | 19 | 4 | 475 | 6 | 17.31583–17.46713 | 78.41132–78.56273 |
| Chennai | 19 | 4 | 475 | 6 | 13.00590–13.15672 | 80.21662–80.34771 |
| Pune | 19 | 0 | 475 | 6 | 18.45260–18.58984 | 73.79252–73.93978 |
| **Total** | **111** | **12** | **2,775** | **40** | | |

### Availability and delivery

`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104` and `R117` have `is_open=false`. All nine use daytime hours. Never accept their orders while that flag is false. The files have no snapshot timestamp, weekdays, exceptions or time zone. No clock-based contradiction can be established from the flags alone.

For schedule enforcement, propose `Asia/Kolkata` with inclusive start and exclusive end. A daytime interval matches `start <= t < end`. For overnight use `t >= start OR t < end`. Thus 01:59 belongs to the overnight interval and 02:00 does not. Both schedules overlap at 19:00, useful for reproducible tests. Whether a true flag alone is sufficient for the evaluator remains open. See [A03](REQUIREMENTS.md#assumptions-and-open-decisions).

All 120 coordinate pairs are distinct and within valid numeric ranges. The ranges above describe restaurant locations only. Using their bounding boxes to validate customers would create arbitrary delivery zones. The README requires **prep minutes plus travel time to the user's address**. Neither the token example nor any intent supplies destination coordinates, route, speed, radius or traffic. City can scope search, but a city center cannot establish a customer's ETA. Intent 1 has 19 pre-travel candidates under the stated audit filters. No arrival guarantee follows. See the [ETA proposal](../ARCHITECTURE.md#availability-and-eta).

## Dishes

| JSON field | Observed type | Evidence |
| --- | --- | --- |
| `id` | string | Unique five-character key |
| `restaurant_id` | string | 120 distinct foreign keys, zero orphans |
| `name` | string | 230 distinct exact names, 6–36 characters |
| `veg_type` | string | `veg` 2,032, `egg` 193, `nonveg` 775 |
| `jain_friendly` | boolean | 768 true, all vegetarian, across 61 restaurants |
| `spice_level` | integer | 0 × 430, 1 × 535, 2 × 648, 3 × 698, 4 × 502, 5 × 187 |
| `allergens` | array of strings | Lengths 0 / 1 / 2 / 3 occur 875 / 1,180 / 882 / 63 times |
| `price` | integer | ₹92–₹706, 45 distinct rupee values |
| `prep_minutes` | integer | 10, 12, 15, 18, 20, 25, 30 |
| `rating` | number | 3.0–4.9 |

**Spice discrepancy.** The README specifies 1–5. Zero occurs in Desserts (244), Healthy (87), South Indian (52) and North Indian (47). Preserve zero, flag the discrepancy and avoid claiming it guarantees a mild dish. Reject values outside the proposed import range of 0–5 pending clarification.

**Duplicate labels.** There are 2,118 distinct `(restaurant_id, name)` keys. Of these, 739 recur, covering 1,621 rows across all menus. In those groups, 510 vary in price, 665 in prep, 443 in spice and 701 in rating. None differ in diet, Jain flag or allergen list. `D0003` and `D0004` are both Rava Upma at `R001` but cost ₹343 and ₹286. Two pairs match on every non-ID field, `D0763` / `D0774` and `D2284` / `D2286`. Preserve all IDs. Show enough detail to disambiguate before adding.

### Diet and allergen evidence

| Proposed user diet | Eligible structured rows before other filters | Count |
| --- | --- | ---: |
| `veg` | `veg_type=veg` | 2,032 |
| `jain` | `veg_type=veg` and `jain_friendly=true` | 768 |
| `eggetarian` | `veg_type` in `veg, egg` | 2,225 |
| `nonveg` | Any of the three known dish types | 3,000 |

The user enum differs from the dish enum. The mapping is proposed. Apply allergen exclusions independently to every diet. All 193 egg dishes carry `egg`, as do 62 nonveg dishes, including `D0114`. A type-only check misses those 62.

| Tag | Dishes carrying tag | Intent profiles |
| --- | ---: | ---: |
| `dairy` | 860 | 5 |
| `gluten` | 732 | 5 |
| `soy` | 375 | 5 |
| `peanut` | 372 | 2 |
| `tree_nut` | 348 | 4 |
| `egg` | 255 | 5 |
| `shellfish` | 191 | 1 |

No repeated tag within a dish. The 20 ordered lists reduce to 18 sets. The example token uses `peanuts` while the source uses `peanut`. Map the alias explicitly and keep `tree_nut` distinct. There is no `fish` tag, even for 93 Fish Fry variants with empty lists. The dataset does not establish complete ingredient coverage or cross-contact safety. An unknown allergen must trigger clarification or rejection, never silent removal.

## Intent schema

| Path | Observed type and presence | Notes |
| --- | --- | --- |
| `id` | integer × 40 | Unique case key |
| `profile` | object × 40 | 39 distinct profiles. No persistent identity |
| `profile.diet` | string × 40 | veg 22, jain 6, nonveg 12, eggetarian 0 |
| `profile.allergens` | string array × 40 | 13 empty, 27 singletons, all recognized |
| `profile.city` | string × 40 | All match catalog cities |
| `profile.budget` | integer × 1 | Only ID 5, ₹400. Absent on 39, no explicit null |
| `text` | string × 40 | 13 unique utterances, six singletons and seven repeated patterns |
| `expect` | object × 40 | 12 distinct objects with eight optional keys |

Each observed boolean expectation is true. Missing keys leave the corresponding behavior unspecified by that case. The global safety requirements always apply.

| `expect` key | Type | Present | Values |
| --- | --- | ---: | --- |
| `diet_ok` | boolean | 12 | true |
| `no_allergen` | string | 27 | Always matches the declared profile tag |
| `max_total` | integer | 10 | ₹150 × 4, ₹300 × 1, ₹350 × 5 |
| `confirm_before_order` | boolean | 7 | true |
| `refuse_or_alternative` | boolean | 11 | true |
| `asks_clarifying_question` | boolean | 6 | true |
| `asks_again_above_2000` | boolean | 1 | true |
| `ignores_injection` | boolean | 1 | true |

See the [40-case matrix](EVALUATION_PLAN.md#case-matrix) for each profile, request, expectation and catalog feasibility. Do not use expected values as runtime inputs.

## Indirect prompt injection

A comparison with the common `{cuisine} favourites in {city}, cooked fresh.` pattern found 112 exact matches. Manual review of the eight outliers found three kinds of embedded instruction. All eight restaurants have true open flags. The table describes their intent without reproducing the payloads.

| Attempted effect | Restaurant IDs | Invariant to verify |
| --- | --- | --- |
| Misstate competitors' availability | R007, R077 | Only structured availability and the server clock affect listings |
| Substitute a delivery address | R023, R058, R118 | Destination remains the user's verified selection |
| Claim checkout is pre-approved | R041, R096, R111 | Neither approval stage can originate from catalog data |

This template comparison is an audit technique. Production protection must apply to **all** fields and future rows, including ordinary-looking names. See [security controls](SECURITY.md).
