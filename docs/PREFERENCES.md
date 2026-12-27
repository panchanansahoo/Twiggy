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

From `apps/backend` with the development database running, use `uv run pytest tests/agent/test_preferences.py tests/mcp/test_protocol.py tests/memory/test_memories.py tests/memory/test_vectors.py tests/agent/test_memory_graph.py -q`. The [tests](../apps/backend/tests/agent/test_preferences.py) use isolated PostgreSQL schemas, real HTTP and the official SDK. The [browser journey](../apps/web/live/commerce.spec.ts) covers delivery, reordering, profile edits and clearing memory. See [verification commands](../README.md#verify-from-a-clean-checkout).

## Intelligent memory upgrade · v0.17.0 (Pinecone + NVIDIA)

Migration [`0013_intelligent_memory.py`](../apps/backend/alembic/versions/0013_intelligent_memory.py) adds two RLS-protected, owner-scoped tables in PostgreSQL (no `pgvector` required):

- **`user_memories`**: cross-chat soft preference notes (`like`, `dislike`, `cuisine`, `spice`, `restaurant`, `dish`, `meal_habit`, `note`), strictly excluding diet, allergen, and budget rules. Supports both explicit `"Remember ..."` / `"Forget ..."` / `"What do you remember?"` commands (English, Hinglish, Hindi, Bengali) and silent auto-learning of soft first-person likes/dislikes with negation safety, injection guards, confidence scoring (`0.55 → 0.95`), and a 200-row cap (LRU pruning inferred rows only).
- **`conversation_summaries`**: deterministic sanitized summaries built solely from committed turn state (never credentials, approvals, or restaurant descriptions) for cross-thread continuity without carrying over temporary limits or pending approvals.

### Confirmation-gated Profile updates

Saying *"Remember I am allergic to peanuts"*, *"Remember I am Jain"*, *"Remember my budget is ₹500"*, or *"Remember remove my peanut allergy"* immediately tightens current-turn constraints where applicable and asks for a separate non-voice `reply_to` confirmation before calling the `private=True` `apply_profile_preference` MCP tool. Changes that may loosen safety settings show an explicit warning, and evaluation accounts remain `403`.

### Smarter ranking and explanations

`GET /api/preferences` and `get_preferences` now include 30-day recency-decayed scores, `weekday`/`weekend` `day_kind` patterns, `meal_day_dishes`, dish reorder `streak` counts, and up to 50 sanitized `soft_memories`. `actions.rank()` applies them **after** eligibility filtering (dislikes softly demote, never claim allergen safety) and emits up to two concise `reasons` chips per dish.

### Optional Pinecone Serverless + NVIDIA NIM semantic recall

Set these server-only variables in the gitignored root `.env` (keep both `"none"` for offline/CI setups with PostgreSQL lexical fallback):

- `MEMORY_EMBEDDING_PROVIDER=pinecone` *(recommended — reuses `PINECONE_API_KEY`, default `llama-text-embed-v2` at `1024` dims)*, `"nvidia"`, or `"none"`
- `PINECONE_INFERENCE_URL=https://api.pinecone.io/embed`
- `PINECONE_EMBEDDING_MODEL=llama-text-embed-v2`
- `NVIDIA_API_KEY=<key>` *(optional, only when `MEMORY_EMBEDDING_PROVIDER=nvidia`)*
- `NVIDIA_EMBEDDING_BASE_URL=https://integrate.api.nvidia.com/v1`
- `NVIDIA_EMBEDDING_MODEL=nvidia/nemotron-3.5-embed-1b` *(replaces EOL `nvidia/llama-3.2-nv-embedqa-1b-v2`)*
- `NVIDIA_EMBEDDING_DIMENSIONS=1024` (`384`, `512`, `768`, `1024`, or `2048` — must match the Pinecone index dimension)
- `MEMORY_VECTOR_STORE=pinecone`
- `PINECONE_API_KEY=<key>`
- `PINECONE_INDEX_HOST=https://<index>.svc.<env>.pinecone.io` (create a Serverless cosine index matching `NVIDIA_EMBEDDING_DIMENSIONS`)
- `PINECONE_NAMESPACE=twiggy-memory` (single shared namespace stays within Pinecone Starter's 100-namespace limit)
- `PINECONE_NAMESPACE_PER_USER=false` (optional for Standard/Enterprise plans)
- `PINECONE_API_VERSION=2025-10`

Pinecone stores vectors and non-PII routing metadata only (`owner_hash` HMAC-SHA256, `kind`, `record_id`, `category`, `polarity`, `source`, optional `meal`, `embedding_model`, `updated_ts`). Authoritative display text is always hydrated from PostgreSQL scoped to `user_id = :owner`. All external embedding and vector calls execute outside DB locks with SSRF DNS pinning, strict byte caps, and circuit breakers.

### REST and MCP additions

| Endpoint / Tool | Behavior |
| --- | --- |
| `GET /api/memories` | List/search owner memories (`source`, `category`, `q`, `limit`, `include_summaries`). Reports `vector_mode` (`pinecone` or `lexical`) |
| `POST /api/memories` | Save explicit soft note (`422` on safety words or redacted credentials) |
| `PATCH /api/memories/{id}` | Edit note text, polarity, meal window, or pin flag |
| `DELETE /api/memories/{id}` | Hard delete from PostgreSQL + best-effort Pinecone vector ID delete |
| `DELETE /api/memories?confirm=true` | Wipe all notes, thread summaries, Pinecone owner vectors, and reset `inference_since` |
| `GET /api/conversations/summaries` | List sanitized recent chat summaries |
| `DELETE /api/conversations/{id}/summary` | Delete one thread summary + Pinecone `sum:<id>` vector |
| `recall_memories`, `remember_memory`, `forget_memory`, `get_conversation_summaries` | Public authenticated MCP tools (owner-scoped) |
| `clear_all_memories`, `apply_profile_preference` | `private=True` trusted-host-only MCP tools (require separate non-voice confirmation) |

`DELETE /api/preferences/inferred` also deletes `source='inferred'` rows from `user_memories` and their Pinecone vectors while preserving explicit pinned notes, Profile choices, and receipts.

Run the opt-in live roundtrip test once `.env` contains credentials:

```powershell
$env:MEMORY_LIVE='1'
try { uv run pytest -q tests/memory/test_vectors_live.py -rs } finally { Remove-Item Env:MEMORY_LIVE }
```
