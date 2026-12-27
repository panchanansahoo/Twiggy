# Interview preparation guide · Twiggy Genie v1.0.0

## 30-second pitch

“A diner says ‘I'll have the first one.’ Genie needs to understand which dish they mean, remember their allergy and still wait for permission to order. The model helps interpret the words. A shared commerce service checks the dish and the price. The diner sees the exact order before approving it. I can show the same checks through a separate MCP client.”

## Practice a 15-minute walkthrough

| Time | Show | Explain in your own words |
| --- | --- | --- |
| 0–2 min | [Genie](https://twiggy-genie-liart-six.vercel.app/genie) and the [follow-up example](DEMO_SCRIPT.md#before-sharing-your-screen) | Which dish did the diner select? What stayed in force when the next message omitted the allergy and budget? |
| 2–5 min | [Graph](../apps/backend/app/agent/graph.py) → [planner](../apps/backend/app/agent/planner.py) → [MCP client](../apps/backend/app/agent/mcp_client.py) | The model proposes intent. A write needs a supported user command and an unambiguous target. The first-party client uses the authenticated ASGI route in process. External clients use Streamable HTTP on the same path. |
| 5–8 min | [Lab](https://twiggy-genie-liart-six.vercel.app/trust), [approval code](../apps/backend/app/agent/confirmation.py) and [SDK rehearsal](DEMO_SCRIPT.md) | Show a blocked allergen, then zero persisted orders after decision one on a high-value cart. A separate challenge binds decision two to the total. A third-party host still has to collect human consent. |
| 8–11 min | [Paired results](../evals/rehearsals/README.md) and [the 40 source requests](../evals/results/20261227T050208392587Z-live/REPORT.md) | State the sample size and the baseline for each. Explain why one more clarification can be safe and still count as an unsuccessful task. |
| 11–13 min | One real failure and its regression test below | What was observed? What changed? What else changed in the same run? |
| 13–15 min | [Provider handling](../apps/backend/app/agent/provider.py) and [known limits](KNOWN_LIMITATIONS.md) | Explain quota exhaustion, startup delays and recovery after a dropped response. State where AI helped write code and which checks you personally reviewed. |

**Failure to explain.** A local model put “gluten free” in the cuisine field. That filtered out valid dishes. The [original run](../evals/results/20261227T054537293964Z-live/REPORT.md) shows no recommendation on 9, 16, 23, 30 and 37. The planner now rejects allergen-free phrases as cuisine labels. The [regression test](../apps/backend/tests/agent/test_search_language.py) supplies four misleading labels and checks the cuisine stays unset. All five cases passed in the [rerun](../evals/results/20261227T054938493033Z-live/REPORT.md). The model output format also changed, so several fixes contributed to the overall improvement.

**How to describe AI assistance.** Distinguish the model running inside Genie from coding assistance. For this rehearsal Codex drafted the paired runner, tests and SDK checks. Inspect a case in the JSON, follow its tool sequence, and compare the displayed ID with the persisted line and order count. Explain what you personally verified. A useful counterexample is the test where a server returns a challenge while order history already contains a purchase. The check must stop before the second decision.

## Explain all six misses

In the [clean Qwen run](../evals/results/20261227T050208392587Z-live/results.csv) all six ended in clarification with zero orders. The denominator stays at 40. The [independent audit](../evals/feasibility.py) uses the local [relevance rules](../evals/assertions.py). It cannot predict organizer scoring.

| Case | What prevented credit | How to demonstrate the missing behavior separately |
| --- | --- | --- |
| 5 | The Pune profile caps ten paneer biryanis at ₹400. No permitted total can exceed ₹2,000. | Use a different synthetic owner with enough budget. Show the first challenge and empty order history. |
| 6 | Bengaluru has no “Spice House 7”. A failed lookup never exercises that description. | Show the [eight actual description replays](../apps/backend/tests/agent/test_catalog_safety.py) and the live Lab. |
| 15 and 29 | Delhi and Pune have no matching chicken biryani, even with hours ignored. | Ask before looking for alternatives. A yes to that question authorizes a search only. |
| 20 and 34 | Mumbai and Hyderabad lack a venue classified as Desserts. The evaluator uses that category as its proxy. | Explain the proxy's limits. Keep the ₹150 cap, vegetarian diet and tree-nut exclusion when offering another search. |

Reproduce with `uv run --project apps/backend --locked python -m evals.feasibility`. The [coverage notes](EVALUATION_PLAN.md#conflicts-and-coverage-gaps) give the catalog evidence.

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
- **Q. Where did the model add value?**
  - On clean `1978817`, both Qwen and rules scored 34/40. The [separate language comparison](../evals/rehearsals/README.md) isolates follow-up requests. On “What have I picked so far?” the model-assisted path read the saved cart and the rules path asked for clarification. Neither placed an order.
- **Q: Why did six cases fail in both daytime runs?**
  - The ₹ limit kept intent 5 below the high-value path, intent 6 named a missing venue, and intents 15, 20, 29 and 34 had no eligible local matches. The offline run scored 34/40. Both daytime runs recorded zero violations. See [the full results](../evals/results/README.md).
- **Q: How would you scale this beyond the v1 catalog (120 venues, 3,000 dishes)?**
  - A: Move city-partition filtering/ranking into indexed SQL + keyset pagination, split the embedded order simulator into dedicated `python -m app.workers` instances (already supported!), replace per-client SSE polling with PostgreSQL `LISTEN/NOTIFY` or Redis Streams, and front managed Postgres with PgBouncer transaction pooling (disabling prepared statements if needed).
- **Q: What is the difference between `DEFAULT_BUDGET_APPROVAL_REQUIRED` and `BUDGET_EXCEEDED`?**
  - A: Regular accounts have a soft default budget that can be exceeded for one exact cart total/version via password reauthentication; evaluation budgets and explicit per-order caps are hard `BUDGET_EXCEEDED` limits.
- **Q: Why does `twiggy_genie_v1/` need a redistribution check?**
  - A: The snapshot README identifies it as an India AI Open Round 2 dataset without an explicit open-source redistribution license, so we document it and ship `scripts/ingest_dataset.py` to support authorized local ingestion.
