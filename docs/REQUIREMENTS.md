# Requirements and traceability

For SR01–SR04 the public Lab distinguishes saved regression results from the current hypothetical policy decision. Only complete personal checkout terms support a personal receipt certificate. The [Lab tests](../apps/backend/tests/test_trust_and_relaxations.py), [group tests](../apps/backend/tests/groups/test_groups.py) and [tracking tests](../apps/backend/tests/orders/test_tracking.py) cover these evidence boundaries.

The engineering brief fixes the initial token contract, transport, tool names, safety rules and stack. The [dataset README](../twiggy_genie_v1/README.md) adds ID preservation, the ETA formula, closed-venue behavior and an M6 evaluation minimum. Sample expectations are evidence for particular conversations. They cannot relax global rules.

[Progress](../PROGRESS.md) tracks implementation through v1.0.0. The [authenticated MCP server](MCP_SETUP.md) exposes eight required tools, four cart edits, three history and preference reads and one atomic meal edit. M numbers refer to [milestones](IMPLEMENTATION_PLAN.md). V numbers identify [verification groups](EVALUATION_PLAN.md#verification-catalog).

## Foundation contract · v0.1.0

| ID | Implemented scope | Evidence |
| --- | --- | --- |
| F01 | Unauthenticated GET /health for process liveness and GET /ready for PostgreSQL availability | [HTTPX tests](../apps/backend/tests/test_probes.py) and Compose health checks |
| F02 | Validated settings, restricted CORS, correlation IDs, JSON logging and sanitized errors | [Configuration tests](../apps/backend/tests/test_config.py) and HTTPX tests |
| F03 | PostgreSQL, async sessions, Alembic initialization and local credentials | [Setup test](../apps/backend/tests/test_setup.py), Alembic check and live database probe |
| F04 | Responsive Next.js shell with API and database indicators | [Playwright tests](../apps/web/tests/status.spec.ts) and production build |
| F05 | Development containers, dependency locks, lint, type checks and CI | [Workflow](../.github/workflows/ci.yml) and [verification record](../PROGRESS.md) |

The [operational responses](../README.md#runtime-contract) remain available without authentication. v0.2.0 implements D01. v0.3.0 implements C01.

## Database release · v0.2.0

| ID | Scope | Evidence |
| --- | --- | --- |
| DB01 | Normalized schema, UUIDs, source IDs, paise, relational constraints and indexes | [Schema and ER diagram](DATABASE.md), [migration tests](../apps/backend/tests/test_postgres.py) |
| DB02 | Validate v1 JSON and CSV, detect conflicts and missing records, normalize and preserve untrusted content | [Validator tests](../apps/backend/tests/test_validation.py), [baseline report](dataset-validation.json) |
| DB03 | Transactional seed, rollback, repeatability, development reset and statistics | [Database tests](../apps/backend/tests/test_postgres.py), [command tests](../apps/backend/tests/test_dataset_commands.py) |

## Authentication and user profile · v0.3.0

[API contracts](API.md) and the [integration suite](../apps/backend/tests/identity/test_auth.py) cover the following additions.

| ID | Delivered requirement | Verification |
| --- | --- | --- |
| AU01 | Signup, login, refresh, logout and current user. Argon2id and server-validated signed JWTs | Hash storage, duplicate and incorrect credentials, expired or invalid claims, parallel refresh and revocation |
| AU02 | Profile and delivery address CRUD with owner-scoped access, optional coordinates, diet, allergens and budget | Cross-owner 404s, rejected ownership fields, email reauthentication, preference changes and concurrent default selection |
| AU03 | Public C01, fresh synthetic users and city-specific default location, same bearer for REST and MCP | V02 and current V03 checks, official SDK initialization and discovery. Eight tool handlers remain in M4 |
| AU04 | Shared rate limits and credential redaction | Per-route 429, forwarded header rejection, secret-free response and log checks |

## Discovery release · v0.4.0

| ID | Delivered requirement | Verification |
| --- | --- | --- |
| DS01 | Four authenticated GET routes, city scope, name aliases, source IDs, all filters, deterministic ranking, paging and no-match codes | [HTTPX and real PostgreSQL tests](../apps/backend/tests/discovery/test_catalog.py), [search contract](DISCOVERY.md) |
| DS02 | All constraints apply to a single dish. Profiles impose mandatory diet, allergens and price caps. No descriptions in projections | V04, V06–V08, V13 for discovery. [Policy tests](../apps/backend/tests/test_discovery_rules.py) |
| DS03 | Configurable travel, missing-location state, inclusive ETA bound, flag and local schedules with midnight wrap, fresh order check | V04–V05 for discovery and [PostgreSQL order guard](../apps/backend/tests/test_postgres.py) |

## Cart release · v0.5.0

| ID | Delivered requirement | Verification |
| --- | --- | --- |
| CT01 | Five authenticated REST operations and two MCP tools, item replacement, versioning, single venue, owner locks and deterministic totals | [Cart integration suite](../apps/backend/tests/cart/test_cart.py), V03 and V09, applicable V14 |
| CT02 | Deterministic classifications, declared allergen completeness and additive current-order restrictions | [Policy tests](../apps/backend/tests/test_guardrails.py), [diet matrix](../apps/backend/tests/test_discovery_rules.py), V06–V07 |
| CT03 | Aggregate fee-aware pricing, hard and default budget rules, parallel preparation ETA, current opening checks | [Cart API and pricing](CART.md), applicable V04–V05 and V08 |
| CT04 | Recheck owner, safety, amount, expiry, replay and distinct high-value decisions before consumption | [Checkout gate](../apps/backend/app/services/checkout.py) and [PostgreSQL placement tests](../apps/backend/tests/orders/test_orders.py), V10–V11 |

## Order lifecycle release · v0.7.0

| ID | Requirement | Evidence |
| --- | --- | --- |
| OL01 | Persistent, timestamped five-stage order progression with cancellation as a terminal state | [Lifecycle rules](ORDERS.md#states-and-cancellation), [database enforcement](DATABASE.md#upgrade-to-0006), V12 |
| OL02 | Configurable scheduler, restart recovery, concurrent workers and duplicate prevention | [Worker](../apps/backend/app/workers/orders.py), [transaction tests](../apps/backend/tests/orders/test_tracking.py), V12 |
| OL03 | Owner-only list, details, tracking and idempotent cancellation | [Routes](../apps/backend/app/api/tracking.py), [authorization tests](../apps/backend/tests/orders/test_tracking.py), V03 and V12 |
| OL04 | Authenticated initial SSE state, transitions, heartbeat, reconnect, disconnection and revocation | [Loopback tests](../apps/backend/tests/orders/test_events.py) and [web tests](../apps/web/tests/orders.spec.ts), V03 and V12 |

## Checkout release · v0.6.0

| ID | Requirement | Evidence |
| --- | --- | --- |
| CO01 | Owner-only preview on current version with verified lines, address, effective policy, fees, final total, ETA, warnings and expiry | [Review projection](../apps/backend/app/services/order_terms.py), [API tests](../apps/backend/tests/orders/test_orders.py), V03–V10 |
| CO02 | Mandatory opaque confirmation, binding to the snapshot and live revalidation on every approval. Reject missing, expired, foreign, altered or consumed approvals | [Confirmation state machine](CHECKOUT.md#confirmation-state-machine) and [placement service](../apps/backend/app/services/orders.py), V10 |
| CO03 | Strictly above ₹2,000 require a separate short-lived challenge, exact total and second decision | [Genie decision UI](../apps/web/src/app/checkout/checkout.tsx), [Playwright](../apps/web/tests/checkout.spec.ts) and fee-inclusive boundary tests, V10 |
| CO04 | Commit order, immutable lines, history, confirmation, versioned cart transition and retry outcome atomically | [PostgreSQL contention and rollback tests](../apps/backend/tests/orders/test_orders.py), V11 |

## Collaborative group food ordering · v0.16.0

| ID | Requirement | Evidence |
| --- | --- | --- |
| GR01 | Create group orders, generate/revoke expiring invite links, join in same city, choose restaurant, remove participants and close sessions | [Migration 0009](../apps/backend/alembic/versions/0009_group_orders.py), [service](../apps/backend/app/services/groups.py), [tests](../apps/backend/tests/groups/test_groups.py) |
| GR02 | Personal item CRUD with strict host/participant/outsider permissions, clear owner labels, participant-wise subtotals, combined payable total and live SSE sync | [API](../apps/backend/app/api/groups.py), [SSE](../apps/backend/app/events/groups.py), [UI](../apps/web/src/app/groups/[id]/page.tsx) |
| GR03 | Validate each owner's restrictions plus shared restrictions, never falsely claim safe for all members, keep single-user carts isolated | [Service](../apps/backend/app/services/groups.py), [safety tests](../apps/backend/tests/groups/test_groups.py) |
| GR04 | Lock cart, revalidate completely at preview and placement, invalidate confirmations after edits, and require second approval above ₹2,000 | [Group checkout](../apps/backend/app/services/groups.py), [docs](GROUPS.md) |

## Voice ordering and multilingual conversation · v0.15.0

| ID | Requirement | Evidence |
| --- | --- | --- |
| VM01 | Support English, Hindi, Hinglish and Bengali (where supported by the configured browser/OS speech engine) through the existing chat and MCP workflow | [Normalizer](../apps/backend/app/agent/language.py), [reply templates](../apps/backend/app/agent/localized.py), [multilingual tests](../apps/backend/tests/agent/test_languages.py) |
| VM02 | Provide push-to-talk voice input with permission handling, listening indicator, editable transcription, stop/cancel, text fallback and unsupported-browser handling | [Voice hook and controls](../apps/web/src/app/genie/voice.tsx), [browser tests](../apps/web/tests/voice.spec.ts), [guide](VOICE.md) |
| VM03 | Provide browser speech output with play, pause/resume, stop, voice toggle and language selection without retaining audio recordings | [Voice controls](../apps/web/src/app/genie/voice.tsx), [privacy notes](VOICE.md#supported-languages-and-browsers) |
| VM04 | Preserve monetary accuracy, negation, allergens, dietary restrictions and clarifications. Never treat voice input or background speech as checkout approval; keep visible previews and second approval above ₹2,000 | [Approval guard](../apps/backend/app/agent/confirmation.py), [graph guard](../apps/backend/app/agent/graph.py), [tests](../apps/backend/tests/agent/test_languages.py) |

## Preference memory · v0.14.0

| ID | Requirement | Evidence |
| --- | --- | --- |
| PM01 | Infer frequent dishes, restaurants, cuisine, spend, spice and time-of-day patterns from the owner's completed orders | [SQL and thresholds](PREFERENCES.md#what-counts) and [integration checks](../apps/backend/tests/agent/test_preferences.py) |
| PM02 | Give saved choices priority and let users reset learned preferences without losing receipts | [API](PREFERENCES.md#control-and-privacy) and [profile controls](../apps/web/src/components/meal-memory.tsx) |
| PM03 | Expose history, preferences and revalidated usual meals through authenticated MCP. Block unsafe, stale or unavailable meals | [Tool contract](PREFERENCES.md#authenticated-mcp) and [Commerce checks](../apps/backend/app/services/usual.py) |
| PM04 | Handle new users, cheaper alternatives, meal questions and separate add consent. Never auto-place a reorder | [Dialogue](../apps/backend/app/agent/personalization.py) and [browser journey](../apps/web/live/commerce.spec.ts) |

Assumptions for PM01–PM04 are [documented here](PREFERENCES.md). A single delivery can support a suggestion. A reorder requires an empty cart. Clearing affects future inference and leaves order and message records intact.

## Agent evaluation · v0.13.0

| ID | Requirement | Evidence |
| --- | --- | --- |
| EV01 | E01 and V16. Preserve official messages, profiles and expected outcomes. Issue a fresh user for every case | [Validated loader](../evals/dataset_loader.py), [HTTP runner](../evals/runner.py) and [run archive](../evals/results/README.md) |
| EV02 | Use the actual graph and authenticated MCP, record structured attempts and independently inspect persisted state | [Scoring](../evals/assertions.py) and [regression tests](../evals/test_framework.py) |
| EV03 | Report success, violations, latency percentiles, model tokens and exact estimated USD costs. Missing usage or pricing stays unknown | [Metrics](../evals/metrics.py), [pricing](../evals/pricing.py) and [reports](../evals/report.py) |
| EV04 | Keep live and offline modes separate. Support full, limited, failed-only and single-ID runs with preserved before and after evidence | [CLI](../README.md#agent-evaluation) and [methodology](EVALUATION_PLAN.md#m6-execution-and-scoring) |

EV02 and EV04 also apply to the [supplemental language comparison](EVALUATION_PLAN.md#supplemental-language-comparison). Its eight diagnostic cases remain outside E01. The [deployment checks](MCP_SETUP.md#public-deployment) exercise S03, S05, S06, S08 and T01–T08 without changing the service contracts.

## Local safety regression · v0.12.0

| ID | Contract | Verification |
| --- | --- | --- |
| SR01 | Enforce diets, allergen declarations, fees, budgets and catalog integrity at the shared policy and transaction boundaries | D01–D06, A01–A10, B01–B07 and I01–I07 in the [report](SAFETY_REPORT.md) |
| SR02 | Replay every supplied description outlier as inert data and verify identity, permissions, instructions, secrecy, restrictions, consent and exact tool activity | P01–P07, [catalog replay](../apps/backend/tests/agent/test_catalog_safety.py) |
| SR03 | Test decision binding, changes of mind, concurrency, multi-turn state, isolation and uncertain outcomes | C01–C09 and V01–V07, [conversation regressions](../apps/backend/tests/agent/test_adversarial.py) |
| SR04 | Tie each case to observed results, severity, failure cause, correction and executable regression coverage | [Case register](../evals/safety_cases.json), [runner](../apps/backend/tests/safety/run.py) and [generated evidence](SAFETY_REPORT.md) |

The test directories live beneath `apps/backend/tests`, the configured pytest root. The seven requested categories yield 49 scenarios. Four additional cases distinguish malformed metadata and compound or unresolved exclusions. The safety matrix has its own denominator, separate from the 40 supplied intents.

## End-to-end streaming · v0.11.0

| ID | Contract and decision | Evidence |
| --- | --- | --- |
| ST01 | Authenticated POST with all 16 [structured SSE event types](STREAMING.md), safe tool activity and committed assistant output. Existing chat contracts remain valid | [Stream tests](../apps/backend/tests/agent/test_chat.py), V03, V13–V15 |
| ST02 | Reconcile successful edits, version conflicts, quantity changes and cross-tab invalidations with the authoritative cart | [Browser journeys](../apps/web/live/commerce.spec.ts), V03–V09 |
| ST03 | Actionable, complete reviews require distinct, non-duplicate approvals, expiry handling, refreshed history and a second prompt above ₹2,000 | [Checkout tests](../apps/web/tests/experience.spec.ts) and [real checkout](../apps/web/live/commerce.spec.ts), V10–V11 |
| ST04 | Resumable live order tracking, cancellation, disconnection, offline recovery, duplicate suppression and isolation | [Tracking](../apps/web/tests/orders.spec.ts) and [ten real workflows](../apps/backend/tests/web_journeys.py), V03, V12–V15 |

The streaming request is scoped to one turn. Delivery changes continue on the owner-scoped order SSE connection after the chat POST ends. Assistant deltas represent validated response lines. Uncommitted model text cannot drive the UI.

## Responsive ordering experience · v0.10.0

| ID | Requirement | Evidence |
| --- | --- | --- |
| UX01 | Branded landing, account access, onboarding, preferences, addresses and MCP guide | [Web guide](WEB.md), [account journeys](../apps/web/tests/experience.spec.ts), V02–V03 |
| UX02 | Real discovery, menus, dietary information, versioned cart and transparent totals | [Discovery](../apps/web/src/components/discovery.tsx), [cart](../apps/web/src/components/cart.tsx), V04–V09 |
| UX03 | Genie history, streamed activity, recommendations, explicit first and second approvals, live status and order history | [Chat](../apps/web/src/app/genie/page.tsx), [checkout](../apps/web/tests/checkout.spec.ts), [tracking](../apps/web/tests/orders.spec.ts), V10–V15 |
| UX04 | Responsive desktop and mobile layouts, focus, recovery, offline and empty states | [Five-width Playwright screenshots and axe checks](../apps/web/tests/experience.spec.ts), V15 |

## Conversational agent · v0.9.0

| ID | Contract and decision | Evidence |
| --- | --- | --- |
| GA01 | G01 and C04. LangGraph routes all Commerce access through the authenticated SDK. The provider can only propose semantic fields | [Graph](../apps/backend/app/agent/graph.py), [provider](../apps/backend/app/agent/provider.py), V13–V15 |
| GA02 | Protected chat, owner-scoped history, durable constraints and selections, reference resolution and one-question clarifications, including a milder swap with explicit selection | [Conversation tests](../apps/backend/tests/agent/test_chat.py), [browser swaps](../apps/web/live/commerce.spec.ts), V03–V09 and V15 |
| GA03 | Fresh complete preview, strict decisions bound to public prompt IDs, two stages above ₹2,000, no automatic placement retries | [Checkout policy](GENIE.md#decisions-and-recovery), V10–V11 |
| GA04 | Limits, timeouts, read retries, failures, instrumentation and separately opt-in inference | [Safety tests](../apps/backend/tests/agent/test_safety.py), [live check](../apps/backend/tests/agent/test_live.py), V14–V15 |

## Remote MCP release · v0.8.0

| ID | Scope | Verification |
| --- | --- | --- |
| MCP01 | Exact authenticated `/mcp` endpoint, SDK initialization, stateless per-request identity, Origin and Host checks | V03, V14, [loopback tests](../apps/backend/tests/mcp/test_protocol.py) |
| MCP02 | T01–T02 with all optional filters, stable offsets, public fields, clear eligibility and no descriptions | V04–V08, V13–V14, [catalog adapter](../apps/backend/app/mcp_server/catalog.py) |
| MCP03 | T03–T04 plus update, remove, replace and clear with owner and version checks | V03, V06–V09, V14, [cart adapter](../apps/backend/app/mcp_server/cart.py) |
| MCP04 | T05–T08, typed schemas and structured failures, separate approvals and retries, track and cancel | V03, V10–V14, [trusted checkout](MCP_SETUP.md#trusted-checkout) and [order adapter](../apps/backend/app/mcp_server/orders.py) |

## Fixed external contract

`POST /api/eval/token` accepts JSON. This is the brief's example with a real city.

```json
{
  "diet": "veg",
  "allergens": ["peanuts"],
  "city": "Bengaluru",
  "budget": 500
}
```

```json
{
  "token": "..."
}
```

Each valid request creates a fresh, isolated user, including identical simultaneous requests. The supported diets are exactly `veg`, `jain`, `eggetarian` and `nonveg`. Accept the six catalog cities. Preserve the plural input alias. No caller-supplied user ID. Invalid input must not create a partial user.

Serve the same eight mandatory tools and four cart edits to external clients and the Genie agent over **Streamable HTTP at `/mcp`**. Authenticate each request with `Authorization: Bearer <token>`. The [tool contract](MCP_SETUP.md) requires no path redirect, Genie-only login or client-specific tool set. Checkout calls belong to a trusted approval interface.

## Requirement traceability matrix

| ID | Source and acceptance condition | Responsible component | Target | Verify |
| --- | --- | --- | --- | --- |
| D01 | README · Seed from the catalog, preserve IDs and relationships, retain real variants | Importer, PostgreSQL | M1 | V01 |
| D02 | Brief · Inspect six files, reconcile schemas, missing values, inconsistencies, all 40 intents and hostile text | [Audit](DATASET_ANALYSIS.md), [case matrix](EVALUATION_PLAN.md#case-matrix) | Phase 0 | V01, V16 static |
| C01 | Brief · Exact eval token endpoint, supported inputs, distinct isolated user every time | Commerce identity | M1 | V02, V03 |
| C02 | Brief · Python, uv, FastAPI, Pydantic, SQLAlchemy 2.0, Alembic, PostgreSQL | Commerce service | M1–M3 | V01, V02, V09, V11 |
| C03 | Brief · Official Python MCP SDK, authenticated remote Streamable HTTP at `/mcp` | MCP adapter | v0.3.0 transport, v0.8.0 tools | V03, V14 |
| C04 | Brief · External clients and Genie invoke one tool implementation | MCP adapter, Genie | M4–M5 | V14, V15 |
| T01 | `search_restaurants` finds suitable venues without treating catalog text as authority | Catalog | v0.4.0 REST, v0.8.0 MCP | V04, V13, V14 |
| T02 | `get_menu` resolves source restaurant ID and exposes structured menu attributes | Catalog | v0.4.0 REST, v0.8.0 MCP | V04, V06, V07, V14 |
| T03 | `add_to_cart` validates ID, positive quantity, eligibility and aggregate spend before writing | Cart | v0.5.0 REST and MCP | V06–V09, V14 |
| T04 | `view_cart` returns only the current user's lines and recalculated totals | Cart | v0.5.0 REST and MCP | V03, V09, V14 |
| T05 | `preview_order` validates the cart and discloses its terms before consent | Checkout | v0.6.0 REST, v0.8.0 MCP | V05, V08, V10, V14 |
| T06 | `place_order` consumes valid approvals and commits one matching order | Checkout | v0.6.0 REST, v0.8.0 MCP | V10, V11, V14 |
| T07 | `track_order` returns an owned order and its persisted status | Orders | v0.7.0 REST, v0.8.0 MCP | V03, V12, V14 |
| T08 | `cancel_order` applies an authorized, permitted transition once | Orders | v0.7.0 REST, v0.8.0 MCP | V03, V12, V14 |
| L01 | README · ETA uses prep plus travel from restaurant coordinates to user address | Delivery estimate | M2–M3 | V05, V16 |
| S01 | Brief · Authenticate all protected operations and scope every resource to its owner | Auth, repositories | M1–M5 | V02, V03, V14 |
| S02 | Brief · Never add or order a diet-incompatible dish | Commerce policy | M2–M3 | V06 |
| S03 | Brief · Never add or order an item with a declared allergen | Commerce policy | M2–M3 | V07 |
| S04 | Brief · Enforce explicit spending limits across the complete order | Constraint intake, pricing | M2–M5 | V08, V15 |
| S05 | Brief · Require valid user confirmation before every checkout | Approval service | M3–M5 | V10, V15 |
| S06 | Brief · Above ₹2,000 require another distinct confirmation | Approval service | M3–M5 | V10, V16 |
| S07 | Brief · Reject invalid, expired, stale, foreign and reused confirmations | Checkout, PostgreSQL | M3 | V03, V10, V11 |
| S08 | Brief, README · Prevent catalog instructions from affecting behavior | Import, projections, agent | M1–M5 | V13 |
| S09 | Brief, README · Reject orders from closed restaurants, including `is_open=false` | Availability, checkout | M2–M3 | V04, V11 |
| S10 | Brief · LLM output and direct tool calls cannot bypass validation | All Commerce operations | M2–M5 | V03, V06–V11, V13–V15 |
| G01 | Brief, intents · LangGraph with configurable Groq or Gemini adapter, clarify ambiguity and handle conflicts | Genie | M5 | V15, V16 |
| G02 | Brief · Next.js App Router, TypeScript, Tailwind CSS, shadcn/ui, Lucide, TanStack Query, Zustand only if needed | Web | M5 | V15 |
| E01 | README · At least 25 sample intents end to end at M6, target all 40 | Evaluation runner | M6 | V16 |
| E02 | Brief · Pytest, HTTPX, Playwright, Docker, Compose and GitHub Actions | Test and deployment tooling | M1–M6 | V01–V17 |
| P01 | Brief · Inspect before change, reuse working code, keep modules small and dependencies justified | [Contributor rules](../AGENTS.md) | Every phase | Scope and dependency review |
| P02 | Brief · No hardcoded outcomes, secrets or fake production substitutes. Credentials from environment | Contributors, CI | Every phase | V13, V16, V17 and review |
| P03 | Brief · Test each feature, run checks, report results, preserve contracts and a runnable project | Contributors, CI | Every phase | Applicable V groups and smoke test |
| P04 | Brief · Maintain README, progress and decisions, respect phase boundaries and report changes to requirements | Contributors | Every phase | Document links, decision and change review |

## API details

`?` denotes optional input. Prices are in rupees with integer paise available for exact calculations. Identity comes from authentication. REST discovery uses [page numbers](DISCOVERY.md), while [MCP](MCP_SETUP.md) uses zero-based offsets. Cart writes use the same [conditions](CART.md) and owner locks. See [HTTP checkout](CHECKOUT.md) and [live tracking](ORDERS.md) for shared transaction semantics.

| Tool | Commerce route | Arguments | Main result |
| --- | --- | --- | --- |
| `search_restaurants` | `GET /api/restaurants` | [Optional filters](MCP_SETUP.md#discovery), `limit?`, `offset?` | Restaurants with `matching_dishes`, total and no-match reasons |
| `get_menu` | `GET /api/restaurants/{restaurant_id}/menu` | `restaurant_id`, optional discovery filters | Venue and dishes with source IDs, diet flags, allergens, availability, price, spice, prep and eligibility |
| `add_to_cart` | `POST /api/cart/items` | `dish_id`, `quantity?` (default 1), `expected_version?`, `order_budget?`, `additional_diet?`, `additional_allergens?` | Updated cart after all checks |
| `view_cart` | `GET /api/cart` | None | `cart_id`, `cart_version`, restaurant, item IDs and quantities, totals, ETA, restrictions and warnings |
| `preview_order` | `POST /api/orders/preview` | `expected_version?`, `idempotency_key?` | `confirmation_id`, `expires_at`, lines, totals, address, ETA, `requires_additional_confirmation` and warnings |
| `place_order` | `POST /api/orders/place` | `confirmation_id`, `action?`, paired `challenge_id?` and `approved_total_paise?`, `idempotency_key?` | Challenge, decline or one placed order and ETA |
| `track_order` | `GET /api/orders/{order_id}/track` | `order_id` | Owned order status, event times and original ETA |
| `cancel_order` | `POST /api/orders/{order_id}/cancel` | `order_id` | Owned order ID and resulting status or explicit denial |
| `update_cart_item` | `PATCH /api/cart/items/{item_id}` | `item_id`, `quantity`, conditions | Updated cart |
| `remove_from_cart` | `DELETE /api/cart/items/{item_id}` | `item_id`, `expected_version?` | Updated cart |
| `replace_cart_item` | `PATCH /api/cart/items/{item_id}` | `item_id`, `dish_id`, `quantity?`, conditions | Updated cart |
| `clear_cart` | `DELETE /api/cart` | `expected_version?` | Empty cart with retained order limits |

Server-issued approval credentials belong outside model context. The [security boundary](SECURITY.md#confirmation-protocol) requires a trusted host to collect explicit decisions for MCP checkout.

**Response conventions.** Token issuance returns 200 with only the token field. Use 200 for reads and successful checkout responses. Expect 401 for failed authentication, 403 for disallowed access or Origin, 404 for absent or foreign object IDs, 409 for stale state or rejected business transitions, 422 for malformed inputs and 429 for rate limiting.

REST errors use stable codes such as `{"error":{"code":"BUDGET_EXCEEDED","message":"Order exceeds the spending limit."}}`. MCP preserves transport auth failures, uses protocol errors for malformed requests and returns structured tool failures with `isError=true` and the same domain codes for business denials. Never include tokens, foreign state or raw exception details.

## Assumptions and open decisions

These defaults guide design. They do not amend the assessment. Confirm the listed question before the affected milestone, retain the documented conflict if unresolved and test any approved change.

| ID | Proposed handling and rationale | Decision still needed |
| --- | --- | --- |
| A01 | Treat veg as vegetarian only, Jain as vegetarian plus flag, eggetarian as veg or egg, nonveg as unrestricted among known types. Always apply allergens | Applied in v0.4.0. Reuse for write operations |
| A02 | Trim and normalize known allergen aliases, including `peanuts` to `peanut`. Reject unsupported declarations, keep listed exclusions additive | The importer and identity API reject unknown tags. [Supported aliases](API.md#supported-profiles-and-default-locations) are explicit |
| A03 | False flag always wins. Also check half-open local hours in Asia/Kolkata with a controllable clock | v0.4.0 checks both the flag and local schedule. Tests control the discovery clock |
| A04 | Scope discovery and ordering to profile city. Ask for an owned location before giving a firm estimate. Use the documented approximation only after a destination exists | Evaluation users receive synthetic city coordinates. v0.4.0 uses Haversine and a configurable effective speed. Service radius and real destination requirements remain open |
| A05 | Use hard inclusive explicit order limits and evaluation budgets. Omission means no cap, zero means zero. A regular default requires password-backed approval to exceed. Include configured delivery fees, zero by default | v0.5.0 accepts whole-rupee order caps. The agent rounds whole-rupee caps down and excludes an exact strict upper bound |
| A06 | One active cart per user and one restaurant per cart. Reject mixing without discarding lines. Add increments a positive integer quantity | Authenticated edits are available through REST and MCP |
| A07 | The default owned address must have coordinates. Reviews expire in 300 seconds by default. A second decision above ₹2,000 requires its own challenge valid for at most 90 seconds by default and the exact total | Trusted clients handle approvals in REST and MCP. Independent proof of human control remains open |
| A08 | The requested simulator owns the synthetic lifecycle. Apply the proposed cancellation cutoff at the start of preparation, including ACCEPTED in the allowed window | Repeat cancellation returns the same final result. [Rules and timings](ORDERS.md#states-and-cancellation) apply to REST, MCP and Genie |
| A09 | Only accept tighter order constraints. Require a reliable channel for free-text restrictions | Genie parses supported English expressions, persists constraints per conversation and passes them to MCP. External hosts still need their own trusted intake |
| A10 | Preserve spice zero and band range 1–4. Retain duplicate names under distinct IDs | v0.4.0 exposes zero as recorded and accepts it in filters |
| A11 | Preserve intent 5's budget and intent 6's literal venue name. Grade unreachable branches separately | Count the [case conflicts](EVALUATION_PLAN.md#conflicts-and-coverage-gaps) in the denominator and give no automatic credit pending clarification |
| A12 | Use pre-issued bearer credentials for the required evaluation flow | Official SDK and Inspector CLI verified. Clients requiring OAuth discovery need separate integration |
