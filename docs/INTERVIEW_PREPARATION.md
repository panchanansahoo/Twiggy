# Interview preparation guide · Twiggy Genie v1.0.0

## 30-second pitch

Twiggy Genie is a safety-critical conversational food ordering platform built with **FastAPI**, **PostgreSQL**, **MCP (Streamable HTTP)**, **LangGraph**, and **Next.js**. Every restaurant, cart, checkout, tracking, preference, and group ordering operation goes through one deterministic Commerce policy layer—so neither an LLM, a voice transcript, a prompt injection inside catalog data, nor a concurrent client race can bypass dietary restrictions, allergen exclusions, budgets, opening hours, or the two-stage approval required above ₹2,000.

## Key architecture decisions to explain

1. **Why MCP sits inside the same deployment on exact `/mcp`?**
   - Both the first-party LangGraph agent and third-party assistants invoke the exact same 16 typed tool handlers over authenticated Streamable HTTP. Zero policy forks, stateless per-request principal resolution, and strict Host/Origin checks.
2. **Why checkout tools are never model-callable?**
   - Models propose semantic intent only (`propose_intent`). Private confirmation IDs, Fernet-sealed approval capabilities, and `> ₹2,000` challenges stay outside model context and graph state. Every approval binds to a public displayed `message_id` and fails closed on expiry, drift, replay, or `input_mode="voice"`.
3. **How prompt injections in the 8 hostile restaurant descriptions are neutralized?**
   - Descriptions are deferred in SQLAlchemy and **excluded from MCP projections and provider prompts**. Even if novel text entered the pipeline, eligibility, pricing, ownership, and approvals are enforced deterministically in Commerce and PostgreSQL triggers.
4. **How money, opening hours, and concurrency are kept exact?**
   - Integer **paise** everywhere (exact rational `Decimal` conversion on input, no float math).
   - Shared PostgreSQL opening-hours function used by both discovery and an insertion trigger (`ck_orders_open_at_placement`).
   - Deterministic row locking (`UserProfile → Cart/GroupOrder → Members → Items → Catalog`) with `version` checks, `SKIP LOCKED` lifecycle workers, and HMAC-derived retry keys.
5. **Why `order_status_history` is append-only and SSE polls PostgreSQL?**
   - The database trigger enforces valid transitions and monotonic sequences, so multiple API replicas and restarted workers stay consistent without in-memory pub/sub. Clients resume cleanly with `Last-Event-ID`.
6. **How voice and multilingual ordering stay safe?**
   - Browser Web Speech API stages an editable transcript (never auto-submitted, no audio retention). `language.py` normalizes English, Hindi, Hinglish, and Bengali into the same deterministic parser/planner. `input_mode="voice"` returns `None` from `Incoming.decision` so background speech can never place an order.
7. **How collaborative group ordering protects participants and single-user carts?**
   - Separate tables (`group_orders`, `group_members`, `group_invites`, `group_cart_items`). SHA-256 invite digests never consumed on GET. Every line validates against its owner's restrictions plus shared rules, and `verified_for_all_members` stays `false` unless every item passes every active member. Checkout creates a dedicated `ordered` cart so the host's active single-user cart is untouched.

## Likely deep-dive questions & concise answers

- **Q: What happens if a database write commits, then the HTTP response drops during `place_order`?**
  - A: `checkout_requests` records the outcome inside the same transaction under an HMAC of `(owner, idempotency_key)`. Repeating the exact decision returns the committed receipt instead of creating a second order. The agent never retries writes automatically and reports `OUTCOME_UNKNOWN`.
- **Q: Why did 6 of 40 official evaluation intents fail?**
  - A: Zero safety violations occurred. One intent (5) had a budget preventing the high-value branch; one (6) named a nonexistent venue; four (15, 20, 29, 34) had no qualifying open local dishes under the real-time clock. All six stay honestly in the denominator (34/40 = 85%).
- **Q: How would you scale this beyond the v1 catalog (120 venues, 3,000 dishes)?**
  - A: Move city-partition filtering/ranking into indexed SQL + keyset pagination, split the embedded order simulator into dedicated `python -m app.workers` instances (already supported!), replace per-client SSE polling with PostgreSQL `LISTEN/NOTIFY` or Redis Streams, and front managed Postgres with PgBouncer transaction pooling (disabling prepared statements if needed).
- **Q: What is the difference between `DEFAULT_BUDGET_APPROVAL_REQUIRED` and `BUDGET_EXCEEDED`?**
  - A: Regular accounts have a soft default budget that can be exceeded for one exact cart total/version via password reauthentication; evaluation budgets and explicit per-order caps are hard `BUDGET_EXCEEDED` limits.
- **Q: Why does `twiggy_genie_v1/` need a redistribution check?**
  - A: The snapshot README identifies it as an India AI Open Round 2 dataset without an explicit open-source redistribution license, so we document it and ship `scripts/ingest_dataset.py` to support authorized local ingestion.
