# Interview preparation guide · Twiggy Genie v1.0.0

## 30-second pitch

Twiggy Genie is a safety-critical conversational food ordering platform built with **FastAPI**, **PostgreSQL**, **MCP (Streamable HTTP)**, **LangGraph**, and **Next.js**. Every restaurant, cart, checkout, tracking, preference, and group ordering operation goes through one deterministic Commerce policy layer—so neither an LLM, a voice transcript, a prompt injection inside catalog data, nor a concurrent client race can bypass dietary restrictions, allergen exclusions, budgets, opening hours, or the two-stage approval required above ₹2,000.

## Key architecture decisions to explain

### Three things to demonstrate

**Who can authorize payment?** In this simulation, the model proposes intent. Commerce binds a short-lived confirmation to the owner, cart version, address and priced lines. The trusted chat host maps the displayed message to the private confirmation. Show how a changed cart invalidates the review and how a retry with the same key returns the same receipt. An external bearer client is responsible for collecting its own human decisions.

**When does Genie ask?** With one selected dish, “make it two” has a clear target. If two cart lines contain paneer, “swap the paneer for something less spicy” needs a question about the source. Once resolved, show milder candidates from the same venue. Selecting one replaces the line at its original quantity. The second interaction authorizes the swap only.

**Which failure led to a change?** The [first live run](../evals/results/20261226T124319061696Z-live/results.csv) stopped at a clarification on intent 1 with no tool calls. The parser was treating constraint words as search terms. Explain the [query cleanup and regression coverage](../evals/results/README.md#fixes-and-limits). The [later run](../evals/results/20261226T124820748043Z-live/results.csv) recorded a ₹272 order after one approval. Several things changed between runs, so avoid attributing the improvement to one edit. The [overnight trace](../evals/results/20261226T184525825936Z-live/tool_traces.jsonl) records a search without a completed checkout. Closed restaurants stay closed and the failure remains in the score.

### Implementation notes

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
- **Q: What happened in the latest model run?**
  - On `ccde6d4`, 32/40 passed live, with five verified orders. Cases 8 and 35 lost provider connectivity. A ₹572 order was stored on 8, but the run still failed the hosted inference requirement. Both single-case reruns passed. The original score stands.
- **Q: Why did six cases fail in both daytime runs?**
  - The ₹ limit kept intent 5 below the high-value path, intent 6 named a missing venue, and intents 15, 20, 29 and 34 had no eligible local matches. The offline run scored 34/40. Both daytime runs recorded zero violations. See [the full results](../evals/results/README.md).
- **Q: How would you scale this beyond the v1 catalog (120 venues, 3,000 dishes)?**
  - A: Move city-partition filtering/ranking into indexed SQL + keyset pagination, split the embedded order simulator into dedicated `python -m app.workers` instances (already supported!), replace per-client SSE polling with PostgreSQL `LISTEN/NOTIFY` or Redis Streams, and front managed Postgres with PgBouncer transaction pooling (disabling prepared statements if needed).
- **Q: What is the difference between `DEFAULT_BUDGET_APPROVAL_REQUIRED` and `BUDGET_EXCEEDED`?**
  - A: Regular accounts have a soft default budget that can be exceeded for one exact cart total/version via password reauthentication; evaluation budgets and explicit per-order caps are hard `BUDGET_EXCEEDED` limits.
- **Q: Why does `twiggy_genie_v1/` need a redistribution check?**
  - A: The snapshot README identifies it as an India AI Open Round 2 dataset without an explicit open-source redistribution license, so we document it and ship `scripts/ingest_dataset.py` to support authorized local ingestion.
