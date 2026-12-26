# Meal preferences and reordering · v0.14.0

Sign in and open **Profile → Meal preferences**. Pick a cuisine, spice level or a restaurant from your past favorites. Leave a choice on automatic to learn it from delivered orders. A first-time user can save a cuisine or spice level immediately. With no matching history, Genie asks what to try.

## Try it in Genie

| Request | Result |
| --- | --- |
| Order my usual | Genie checks a complete meal and displays the restaurant, quantities, current line prices, fees, total and ETA. Add it to the cart or decline |
| What do I usually order for dinner? | The same check restricted to dinner orders |
| Something like last time but cheaper | Genie checks the latest delivered meal and searches for currently eligible single dishes in its cuisine. The previous paid total sets a strict ceiling including today's delivery fee. A tighter current limit still applies |
| Recommend something for dinner | Rank eligible dishes using saved choices and dinner patterns |
| Show my preferences | Effective choices and the usual range of order totals |
| Show my order history | Recent receipts with restaurant, status and original total |

The cheaper search compares a single serving to the previous **whole order**. It uses the cart's whole-rupee budget precision, rounding the ceiling down after subtracting one paise. If the original meal fails current validation, Genie stops and asks for an alternative. It never substitutes another dish or restaurant into a reorder.

## What counts

[PostgreSQL queries](../apps/backend/app/services/preferences.py) start with the authenticated owner's delivered orders. The time is **placement** in Asia/Kolkata, shared by all six dataset cities. Breakfast runs from 05:00 until 11:00, lunch until 17:00, dinner until 23:00 and late until 05:00. End times are exclusive. Omitting the meal includes all hours.

- Group dishes by ID. Keep ten by purchase count, then units, recency and ID. Keep five venues and cuisines by distinct purchases, then recency and a stable key. Use current catalog names and classifications for these summaries. Receipt lines retain their original names and prices.
- Infer spice by units, breaking ties by latest purchase and then lower level. The typical range is the discrete 25th and 75th percentiles of final totals in integer paise. One delivery gives one observed price. No observations give a null range. The range cannot change a budget.
- Group complete meals by restaurant and the exact map of dish IDs to quantities. Frequency wins, followed by recency and order ID. For a usual, saved cuisine, favorite and spice narrow the choices. An explicit cuisine bypasses a saved favorite. A requested spice takes priority over a saved spice and must match every line. A latest request ignores the favorite and checks only the newest delivery in the time window. If it conflicts, no older meal takes its place.
- [Recommendation ranking](../apps/backend/app/agent/actions.py) applies after current eligibility checks. A saved match scores 32 per field. Inferred restaurant and cuisine score 4 each, spice and frequent dish 2 each, and a price within the historical upper quartile 1. Explicit search filters take priority. Cheaper searches sort by price first. Remaining ties use rating, ETA, price and source ID.

## Control and privacy

Use the same bearer authentication as [profile](API.md). No client supplies an owner ID.

| REST operation | Contract |
| --- | --- |
| `GET /api/preferences` | Optional `meal` of `breakfast`, `lunch`, `dinner` or `late`. Returns effective values, `explicit` choices, `completed_orders`, `frequent_dishes`, `favorite_restaurants`, `cuisines`, `meals` and `spending_range` |
| `PATCH /api/preferences` | Supply any of `preferred_cuisine` (catalog name), `preferred_spice_level` (integer 0–5) and `preferred_restaurant` (local restaurant source ID). Omitted fields stay unchanged. JSON null restores inference for that field |
| `DELETE /api/preferences/inferred` | Set this profile's cutoff to database time and return the reset summary. Only orders placed after the cutoff can contribute once delivered |

Clearing learned preferences retains explicit choices, receipts, chat history and active carts. It also excludes outstanding pre-clear orders when they arrive. It does not disable future learning. Saving or clearing increments the profile version so an outstanding meal offer cannot be accepted on old terms.

## Authenticated MCP

The [registry](../apps/backend/app/mcp_server/tools.py) exposes three new reads and one atomic cart operation.

| Tool | Arguments and behavior |
| --- | --- |
| `get_order_history` | `page` starts at 1. `limit` defaults to 10, maximum 25. Returns order summaries and purchased lines across all statuses, without delivery addresses |
| `get_preferences` | Optional `meal`. Same projection as REST |
| `get_usual_order` | Optional `meal`, `latest`, `cuisine`, `spice_level`, `max_spice`, `max_eta_minutes` and [cart constraints](CART.md). Returns `empty`, `blocked` with a reason, or `ready` with a fresh quote and structured `offer_id` |
| `add_usual_to_cart` | Trusted clients repeat the same arguments and the returned `offer_id` after a separate decision. The entire meal must pass again under lock. Returns the committed cart |

A receipt or frequency list says nothing about present safety. [Commerce](../apps/backend/app/services/usual.py) requires an empty cart and checks diet, all exclusions, budget, location, venue hours, availability, price and ETA before offering a meal and again on acceptance. Failed reads roll back provisional changes. A changed quote cannot partially populate a cart.

The offer digest detects changes to the owner, source order, profile and cart versions, query or quote. It gives no checkout authority. In [Genie](GENIE.md), reply to the latest `usual` message with a separate yes and its public `message_id` in `reply_to`. A different turn retires the offer. The planner cannot call the atomic operation. Checkout still requires a fresh preview and independent approval, followed by the separate high-value challenge above ₹2,000.

## Verify

From `apps/backend` with the development database running, use `uv run pytest tests/agent/test_preferences.py tests/mcp/test_protocol.py -q`. The [tests](../apps/backend/tests/agent/test_preferences.py) use isolated PostgreSQL schemas, real HTTP and the official SDK. The [browser journey](../apps/web/live/commerce.spec.ts) covers delivery, reordering, profile edits and clearing memory. See [verification commands](../README.md#verify-from-a-clean-checkout).
