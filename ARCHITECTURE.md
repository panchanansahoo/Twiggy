# Twiggy Genie architecture

**v0.16.0 · 26 December 2026.** The foundation, database CLI, [identity API](docs/API.md), [discovery API](docs/DISCOVERY.md), [cart service](docs/CART.md), [checkout](docs/CHECKOUT.md), [live tracking](docs/ORDERS.md), [remote MCP server](docs/MCP_SETUP.md), [Genie agent](docs/GENIE.md), [voice and multilingual ordering](docs/VOICE.md) and [collaborative group ordering](docs/GROUPS.md) are implemented. The [ordering app](docs/WEB.md) supports browsing, chat, voice controls, shared group carts, checkout and tracking. See [requirements](docs/REQUIREMENTS.md) and [security](docs/SECURITY.md).

## Implemented foundation

The status page calls the FastAPI probes. API clients also reach account, profile, address and evaluation routes, and the official SDK serves authenticated Streamable HTTP on the same ASGI application. The web app calls a same-origin Next.js handler. Probes and manual bearer clients still use the public API URL directly. The backend is a FastAPI factory with typed Pydantic settings, per-process SQLAlchemy async engine and session factory, request-scoped sessions and engine disposal at shutdown. Alembic uses the same URL builder, an independent unpooled online connection and the SQLAlchemy model registry. The initial revision creates 21 application tables. Revision 0002 adds two more.

The web shell runs both probes concurrently through TanStack Query, applies a five-second client timeout, repeats checks every 30 seconds while visible and permits manual refresh. Only an explicit database failure response indicates unavailability. An unreachable readiness endpoint produces an unknown database state. The status shell loads no catalog or identity data.

### Accepted decisions for v0.1.0

| ADR | Decision and reason | Consequence |
| --- | --- | --- |
| 008 | Keep the current workspace as the monorepo root and give each application its own package manager and lockfile | Existing dataset paths and documentation remain intact. Build and lint commands use application directories |
| 009 | Separate liveness from readiness. Use a bounded SQL query with no schema prerequisite | An outage returns 503 on readiness without causing process liveness failures. Connectivity does not guarantee future migrations are current |
| 010 | Build the SQLAlchemy URL from validated fields and a secret value. Inject the service hostname only in Compose | One root configuration supports both native and containerized backends. The browser receives only an explicitly public API URL |
| 011 | Keep app logs structured, avoid raw paths and bodies, and wrap error handling in CORS and correlation middleware | Operators can match redacted failures to responses by ID. Secrets and detailed exception messages are intentionally omitted |

### Accepted decisions for v0.16.0

| ID | Decision | Consequence |
| --- | --- | --- |
| 076 | Model collaborative ordering in four dedicated tables (`group_orders`, `group_members`, `group_invites`, `group_cart_items`) in [migration 0009](apps/backend/alembic/versions/0009_group_orders.py) | Zero changes to existing single-user cart tables. Placing a group order creates a dedicated `carts` row with `status='ordered'` so existing `orders` and live tracking work untouched |
| 077 | Store only SHA-256 digests of invitation, confirmation, and challenge tokens; never consume invite tokens on GET | Shared URLs cannot be accidentally consumed by link prefetchers. Revoked, expired, and exhausted invites fail cleanly with explicit codes |
| 078 | Lock `group_orders`, members, profiles (sorted by UUID), items, and catalog rows on checkout; invalidate confirmations on every group mutation | Deadlock-free concurrency. Any cart, member, restaurant, restriction, or profile drift forces a fresh preview. Totals above ₹2,000 require a second distinct approval |
| 079 | Stream shared cart snapshots over authenticated SSE (`GET /api/groups/{id}/events`), re-checking auth and active membership on every poll | Immediate multi-user updates without WebSocket state or URL tokens; removed participants and revoked sessions disconnect cleanly |

### Accepted decisions for v0.15.0

| ID | Decision | Consequence |
| --- | --- | --- |
| 072 | Normalize English, Hindi, Hinglish and Bengali phrases in a pure pre-parser and render trusted reply templates around validated data | Reuses the existing deterministic constraints, planner, LangGraph flow and 16 MCP tools. Catalog names stay untranslated and no separate voice ordering backend is created |
| 073 | Use the browser Web Speech API (`SpeechRecognition` / `webkitSpeechRecognition` and `speechSynthesis`) with push-to-talk, editable staging and no recording retention | Avoids server audio storage and extra speech-provider secrets. Recognition and Bengali voice availability depend on browser/OS support, with automatic text fallback |
| 074 | Treat `input_mode: "voice"` as untrusted for checkout and meal-add approval. Omit `reply_to` in the UI and return `None` from `Incoming.decision` for non-text input | Background speech or edited-from-voice affirmatives cannot approve a preview, second challenge or meal reorder. Users confirm through explicit buttons |
| 075 | Normalize Indic digits and fail closed on negated commands, unknown allergens and ambiguous budgets | Prevents unsafe mutations or guessed caps while keeping safety checks independent of model output |

### Accepted decisions for v0.14.0

| ID | Decision | Consequence |
| --- | --- | --- |
| 068 | Compute [meal patterns](docs/PREFERENCES.md) in PostgreSQL on demand from owner-scoped deliveries | One source of truth and no separate vector store. Measure query latency for large histories before introducing caches |
| 069 | Persist choices and an inference cutoff in the profile. Use placement time in Asia/Kolkata | A reset preserves receipts and prevents an in-flight order placed before reset from reintroducing preferences |
| 070 | Use three read tools and one trusted-host MCP write for a complete meal | Previewing a suggestion leaves cart state unchanged. A multi-line add rechecks all items under one lock and commits once. Checkout approval stays independent |
| 071 | Match usual meals by exact quantities and restaurant. Resolve the latest delivery before applying filters | Do not silently substitute a partial meal, an older matching order or a different venue |

### Accepted decisions for v0.13.0

| ID | Decision | Consequence |
| --- | --- | --- |
| 063 | Use a new loopback API and an isolated migrated schema for each run. Keep the PostgreSQL trigger and real opening clock | The evaluator shares production Commerce and graph code. No user schema resets or clock disagreement with checkout. Results depend on local time |
| 064 | Record a projected copy of SDK call results in an evaluation-only client subclass that delegates to the real transport | The agent sees the same authenticated tools. No service, repository or hidden capability enters its prompt. One serial evaluator owns each private application instance |
| 065 | Read exact profiles from the original snapshot and generate only explicitly labeled follow-ups from requests and displayed options | Expected outcomes remain evaluator-only. Unexercised branches remain visible even when the safe behavior is to stop |
| 066 | Measure actual model usage per turn, use dated decimal prices, retain failed trials and pace live runs | No artificial offline costs. A rejected model request can retry once on HTTP 429. A placement is never retried by the harness |
| 067 | Remove serving, timing, dietary and conversational words from literal menu search terms. Preserve numbers in named venues and reject diet words proposed as cuisines | Discovery no longer searches for a full sentence as a dish. Ambiguous or missing venues remain unresolved |

### Accepted decisions for v0.12.0

| ID | Decision | Consequence |
| --- | --- | --- |
| 059 | Validate raw and canonical allergen cardinality and require affirmative availability in the shared guard | Malformed representations fail closed even before database constraints apply. Known false availability retains its specific denial |
| 060 | Collect complete allergen lists and keep unknown exclusions unresolved until clarification. Validate edit references before tool dispatch | Neither another filter nor a first matching option silently resolves ambiguity. A replacement can still specify one source and one destination |
| 061 | Compare all eight untrusted descriptions against the same seeded menu in disposable PostgreSQL schemas | Changing one column isolates its effect on the MCP projection, tool sequence, model inputs and checkout. No catalog file changes |
| 062 | Drive the [safety report](docs/SAFETY_REPORT.md) from actual pytest phase outcomes and the [case register](evals/safety_cases.json) | A missing or skipped safety check fails the case. Shared tests count once in the distinct node total. Hosted inference remains separate |

### Accepted decisions for v0.11.0

| ADR | Decision and reason | Tradeoff |
| --- | --- | --- |
| 055 | Use [authenticated fetch SSE](docs/STREAMING.md) per chat turn. Preserve the JSON and NDJSON clients. Stream real executor attempts, validated cart writes and committed assistant text | MCP cart writes can finish independently of chat persistence. Consumers must reconcile uncertain outcomes and never replay POSTs |
| 056 | Use a per-tab, owner-scoped thread pointer and authenticated history to resume a committed review. Revalidate cart snapshots, deadlines and public prompt IDs before enabling decisions | The browser can display an interrupted state while an earlier turn holds the claim. Server checks remain mandatory |
| 057 | Share the resumable order journal between the tracking page and the latest order in chat. Broadcast invalidations between tabs and refetch the authenticated cart | Multiple tabs each maintain their own read connection. No credentials or snapshots cross the broadcast channel |
| 058 | Run a [separate real web suite](apps/backend/tests/web_journeys.py) against a disposable migrated schema and an accelerated worker. Verify actual tool names and policy outcomes in the log | Requires a prior production build and browser. Rules mode verifies the commerce path without measuring hosted inference |

### Accepted decisions for v0.10.0

| ADR | Decision and reason | Tradeoff |
| --- | --- | --- |
| 051 | Exchange signup, login and guest responses for an HttpOnly, Strict session cookie in [Next.js](apps/web/src/app/api/[...path]/route.ts). Forward the bearer only to allowlisted FastAPI routes | Adds a server hop. Without refresh-token storage, expiry requires a new sign-in. The public evaluation API and MCP stay independent |
| 052 | Use the existing evaluation contract for isolated guest browsing. Keep a single cart query per owner. Reject silent cart transfers | Guest activity belongs to the temporary owner. The account and city switch interfaces explain the separation |
| 053 | Stream completed tool observations and validated reply lines with opt-in NDJSON. Only a final persisted message can present actionable approvals. Bind decisions to its public ID | A user can see activity during a turn. Generated text waits for validation and persistence. Lost results require checking history |
| 054 | Use local font and illustrative WebP artwork with live catalog text, prices, availability and restrictions | The snapshot supplies no verified venue photographs. Images convey categories and never determine eligibility |

### Accepted decisions for v0.9.0

| ADR | Decision | Consequence |
| --- | --- | --- |
| 047 | Run one bounded LangGraph turn per authenticated request. Use the Python SDK on a fixed loopback `/mcp` endpoint | The [HTTP host](apps/backend/app/api/chat.py) loads and saves conversation data. The graph resolves all Commerce state via the same tools as external clients |
| 048 | Only offer a semantic function to Groq or Gemini. Extract restrictions from original text and render responses from validated records | Model output cannot authorize placement or select an arbitrary tool. With a missing key or provider error, a limited rule-based grammar remains available and reports its mode |
| 049 | Bind each decision to its own public assistant message ID. Keep approval material in a separate encrypted field using Fernet and a domain-separated key derived from the signing secret, owner and thread | A delayed first decision cannot approve a later prompt. Rotating the secret invalidates pending capabilities. The browser page and chat both reuse the MCP or REST checkout transaction |
| 050 | Use a 90-second per-thread claim with a 65-second turn timeout. Save history, sanitized metrics and checkpoint atomically after the turn | No pool connection is held across the nested MCP request. Concurrent turns receive 409. After an interrupted turn, a stale claim discards pending approval. A lost placement result requires checking order history |

### Accepted decisions for v0.8.0

| ADR | Decision | Consequence |
| --- | --- | --- |
| 043 | Run the official SDK inside the FastAPI lifespan on a direct `/mcp` route. Use stateless Streamable HTTP with JSON responses | Each request resolves one active bearer. A fresh ASGI state and database session isolate owners across parallel calls and token changes |
| 044 | Declare 12 tools in a typed [registry](apps/backend/app/mcp_server/tools.py). Project catalog fields explicitly, keeping source IDs and applying offset after Commerce ranking | Both transports use the same policies. Extra arguments fail validation. MCP tool denials return structured codes without raw inputs |
| 045 | Reuse the checkout transactions and map the same owner-scoped retry keys across transports | A lost placement can be retried across REST and MCP. Cart display fields stay outside approval fingerprints |
| 046 | Deliver full preview and challenge credentials in structured results for a trusted host, omit them from text, and mark checkout tools app-only | Hosts must enforce the boundary. A bearer and two challenges cannot establish independent proof of human control. See [trusted checkout](docs/MCP_SETUP.md#trusted-checkout) |

### Accepted decisions for v0.7.0

| ADR | Decision and reason | Consequence |
| --- | --- | --- |
| 038 | Make the persisted [simulator](docs/ORDERS.md) authoritative for synthetic deliveries. Store the current deadline and last effective transition time | New REST and event states are uppercase. Lowercase database values and the existing `placed` checkout receipt remain compatible |
| 039 | Run a scheduler per enabled API process. Lock up to 50 due orders with `FOR UPDATE SKIP LOCKED` and advance from saved deadlines | Workers share work without per-order timers. Failed transactions leave the previous state intact. Recovery records every missed step |
| 040 | PostgreSQL validates transitions and appends history in the order transaction, including initial placement | The journal is append-only. The trigger replaces the old checkout insert. Independent clients can resume from one ordered sequence |
| 041 | Apply cancellation under the same order lock and advance overdue steps before deciding | Only PLACED and ACCEPTED can cancel. Cancellation is idempotent and cannot race through the preparation boundary |
| 042 | Serve the committed journal through authenticated SSE and use bearer-authenticated fetch in the browser | No token in the URL or per-process subscription registry. Polling cost scales with subscribers. Recheck revocation and release database connections between polls |

### Accepted decisions for v0.6.0

| ADR | Decision and reason | Consequence |
| --- | --- | --- |
| 033 | Issue opaque, owner-scoped review credentials bound to locked database terms, default address and expiry. Store a typed JSON snapshot and credential digest | Reprice and compare the snapshot on each approval. Address, restrictions and availability matter even if the total stays the same |
| 034 | First-party Genie renders the server terms directly. Over 200,000 paise the first decision only issues a separate short-lived challenge. Require a later decision with that challenge and the exact amount | No boolean, repeated first request or model action satisfies stage two. A bearer authorizes REST actions. Independent proof of a human for external assistants remains unresolved |
| 035 | Serialize on the owner profile before the confirmation and cart. Commit the consumption, immutable items, order history, finalized cart, replacement cart and retry result together | The version increases across carts. Concurrent previews cannot double-order. Replays with the same key recover the committed result |
| 036 | Keep retry keys and capabilities out of database plaintext. Derive recoverable keyed responses using HMAC with a separate context, fresh request UUID and server secret | No raw credential store. Secret rotation can invalidate pending keyed retries. See [retry guarantees](docs/CHECKOUT.md#transaction-and-retry-guarantees) |
| 037 | Add a persistent per-dish availability flag, initially true since the source has no stock feed. Preserve operational changes across reimport | Discovery, cart and checkout share one availability policy. The database still checks venue opening at order insertion |

### Accepted decisions for v0.5.0

| ADR | Decision and reason | Consequence |
| --- | --- | --- |
| 028 | REST and MCP share the same owner-scoped cart service, pricing and deterministic food policies. The SDK's low-level server accepts strict Pydantic commands and returns sanitized structured failures | Tool callers cannot supply approvals or substitute ownership. The internal preview and checkout gate also reprice and revalidate server state |
| 029 | Treat a validated zero allergen count as distinct from an absent or inconsistent declaration | Upgrading requires a validated reseed. Incomplete dishes cannot qualify. The dataset supplies no cross-contact guarantees |
| 030 | Lock the owner profile even for the first add. Then lock cart state and current catalog records. Increment versions under that lock and optionally check the caller's expected version | Concurrent increments compose. Competing edits with the same version have one winner. Clearing retires the old cart, preserves restrictions and carries the version forward |
| 031 | Preserve tighter structured restrictions even when a proposed dish fails. Apply their intersection to discovery and the whole cart | A failed mutation can advance the restriction version without changing lines. See [version semantics](docs/CART.md#versioning-and-restrictions). A later model omission cannot erase a limit |
| 032 | Explicit limits and evaluation budgets are hard. Password accounts may reauthenticate to approve an exact total above their default. Fees default to zero. Use the longest prep time plus one trip | Reapproval is required when terms change. Permission to exceed a default grants no checkout approval. Two server-recorded checkout decisions are required above 200,000 paise |

The [checkout gate](apps/backend/app/services/checkout.py) verifies the confirmation and marks it consumed inside the [order transaction](apps/backend/app/services/orders.py). The [state machine](docs/CHECKOUT.md#confirmation-state-machine) records the approval sequence and deadlines.

### Accepted decisions for v0.4.0

| ADR | Decision and reason | Consequence |
| --- | --- | --- |
| 023 | Read the saved profile and same-city default address together. Fetch that city's venues and dishes with all tags grouped by dish in PostgreSQL. Apply one predicate per dish before grouping the results | Filters cannot combine attributes across items. The current city slice is 500 dishes. Move filtering and pagination further into SQL if that bound grows |
| 024 | Treat a stored budget as a hard single-item ceiling for discovery. Intersect diet predicates and union allergen exclusions. Preserve repeated names by original source ID | Menu search and direct dish lookup share the same restrictions. Aggregate spend and conversational caps still need checkout enforcement |
| 025 | Use deterministic, stable ordering with source ID tie breaks. Paginate after filtering and ranking | Repeating a read with unchanged data and opening status yields the same page. Time, menu or profile changes can shift pages |
| 026 | Use one PostgreSQL opening-hours function for search and the order trigger. Require both the availability flag and a matching local interval | Discovery uses one server instant. Placement locks the venue and city and reads a fresh wall clock. The database rejects an order after closure |
| 027 | Estimate travel at a configurable effective 20 km/h using Haversine distance. Round up only the travel minutes | Missing coordinates and closed venues cannot qualify against a deadline. Traffic and route data remain unavailable |

### Accepted decisions for v0.3.0

| ADR | Decision and reason | Consequence |
| --- | --- | --- |
| 017 | Supersede 003 with signed access JWTs for both REST and MCP. Both adapters use the same database-backed [principal resolver](apps/backend/app/services/auth.py) | Authentication requires a current session on every request. JWTs contain identifiers, purpose and validity information. User privileges and restrictions remain in PostgreSQL |
| 018 | Use independent login sessions with a single refresh digest and fixed expiry. Lock the session to rotate and increment its generation | The previous pair stops working immediately. Reuse revokes the session. Clients must serialize refresh and sign in again after a lost rotation response |
| 019 | Create a separate credential-free evaluation user, profile, allergen links, address and session in one transaction per request | Existing accounts cannot be selected or converted. The original city, diet, allergens and limit stay fixed. No password login or refresh is possible |
| 020 | Use the mean of the supplied restaurant coordinates per city as a reproducible evaluation location. This qualifies 007 for synthetic users only | Real accounts have no generated destination. A location change clears stale coordinates. The future ETA calculation must label its assumptions |
| 021 | Lock the profile for address and preference edits, scope lookups by owner and enforce one default with a partial unique index | Profile version changes on edits. A new default sets the profile city. A foreign UUID and a missing UUID have the same response |
| 022 | Share fixed-minute counters in PostgreSQL and commit them independently of endpoint transactions | Limits survive worker restarts and count denied attempts. Callers behind one proxy share a quota unless a trusted edge supplies client identity |

The [MCP adapter](apps/backend/app/mcp_server/transport.py) checks Origin and the bearer before handing requests to the stateless SDK. It passes the principal through request state and strips Authorization and Cookie headers. The SDK enforces configured Host values. No model, payment processor or dispatch integration runs.

## Target system boundary

```mermaid
flowchart TD
    Web[Next.js web] --> Genie[Genie / LangGraph]
    Genie <--> Provider[Groq or Gemini adapter]
    Genie --> Client[Python MCP client]
    Client --> MCP["Authenticated /mcp"]
    External[External MCP assistant] --> MCP
    MCP --> Tools[Eight mandatory tools and four cart edits]
    Tools --> Commerce[Commerce operations and policy]
    REST[Commerce HTTP routes] --> Commerce
    Human[Trusted user constraints and approvals] --> Commerce
    Commerce --> DB[(PostgreSQL)]
```

The Commerce API and MCP server share one Python deployment. Genie uses the same authenticated MCP tools as external clients. The graph has no database client. Approval and constraint capture belong to trusted user interactions. All writes go through Commerce.

| Boundary | Responsibilities | Forbidden shortcut |
| --- | --- | --- |
| Web | Next.js App Router, TypeScript, Tailwind CSS, shadcn/ui and Lucide. TanStack Query refreshes server state. Add Zustand only for demonstrated local UI needs | No client-computed eligibility or balances as authority |
| Genie | LangGraph collects intent, pauses for missing facts, uses the remote tools, summarizes verified results and waits for user decisions | No local cart replica, direct SQL, direct ordering REST calls or implicit approval |
| Provider adapter | Select Groq or Gemini via server configuration. Translate typed messages and tool proposals, apply timeouts and bounded steps | No credentials, raw catalog descriptions, expected answers or unrestricted network tools in prompts |
| MCP | Official Python MCP SDK with Streamable HTTP, validated principal, strict inputs, safe projections and structured errors | No tool-specific policy fork or identity inferred from a transport session |
| Commerce | FastAPI and Pydantic at ingress. Identity, catalog, pricing, eligibility, delivery, authorization and order lifecycle in shared operations | No route that skips policy by being internal |
| Persistence | SQLAlchemy 2.0 units of work, Alembic migrations and PostgreSQL constraints, explicit transaction boundaries | No durable state owned by the graph or process memory |
| Operations | uv manages Python dependencies. Docker Compose runs the services and PostgreSQL. GitHub Actions exercises clean builds and tests | No secret material in images, source, prompts or CI output |

## Database design

The [database guide](docs/DATABASE.md) is the current schema reference, including the ER diagram, field mapping, migration, import, statistics, tests and reset procedure. The [initial revision](apps/backend/alembic/versions/0001_create_normalized_schema.py) supersedes the Phase 0 logical sketch. Revision `0004` adds the cart restrictions and allergen completeness fields. Revision `0005` adds operational availability, confirmation snapshots, challenges and a retry ledger. [Revision 0006](apps/backend/alembic/versions/0006_order_lifecycle.py) adds the journal trigger, accepted state and indexed deadlines. [Revision 0007](apps/backend/alembic/versions/0007_chat.py) extends conversations and messages for server-managed checkpoints. [Revision 0008](apps/backend/alembic/versions/0008_preferences.py) adds saved preferences and a reset cutoff.

### Accepted decisions for v0.2.0

| ADR | Decision and reason | Consequence |
| --- | --- | --- |
| 012 | Use PostgreSQL UUID keys internally and unique text source IDs for catalog interoperability. This refines ADR 002 | Foreign keys survive reseeding. External IDs retain their leading zeros. Duplicate names remain distinct |
| 013 | Use integer paise for stored money. Convert rupees with exact arithmetic and reject fractional paise | The public rupee contract remains unchanged. Future endpoints must convert at the boundary. A database trigger protects purchased line snapshots |
| 014 | Read JSON as canonical, validate against the CSV mirrors and archive the exact four catalog files by name and SHA-256 | All five data files must pass before publication. Evaluation records remain outside production storage. Each changed file adds a retained version |
| 015 | Normalize cuisines, cities, diets and allergens with lookup tables. Keep dish classifications and the Jain flag separate from user diets | New supported diet and allergen codes can be added without changing column types. New eligibility policies still require explicit review |
| 016 | Serialize seed runs, upsert by stable identifiers and reconcile allergen memberships inside one PostgreSQL transaction | A late error rolls back the entire publication. No reset or destructive replacement is needed for ordinary seeding |

The CLI constructs a typed snapshot before connecting. It passes only that snapshot to the importer. An explicit validation report contains counts, file hashes and warnings. Inert descriptions are deferred in the ORM. The CLI and probes never publish restaurant prose. The [v0.2.0 test results](PROGRESS.md) cover snapshot immutability and rollback.

## Availability and ETA

The [snapshot](docs/DATASET_ANALYSIS.md#availability-and-delivery) has nine explicitly closed venues and twelve overnight schedules. A false flag vetoes ordering. [Revision 0003](apps/backend/alembic/versions/0003_restaurant_hours.py) checks local time including midnight wrapping and rechecks on placement. Search may list closed venues only with clear status.

1. Use the user's city for discovery. Ask for a verified owned destination for an address-specific quote. Never derive a destination from venue text. A missing location blocks preview with `LOCATION_REQUIRED` under A04.
2. The source formula for one dish is `prep_minutes + travel_minutes`. Use maximum line prep for one kitchen preparing items concurrently. The source does not model batch sizes or kitchen queues.
3. [Single-dish ETA](docs/DISCOVERY.md#delivery-and-opening-hours) uses great-circle distance and `ceil(60 × distance_km / TRAVEL_SPEED_KMH)`. The dataset supplies no speed. Missing coordinates or a closed venue produce a null ETA.
4. Compare the projected arrival against the user's deadline using the current clock. Preserve the original deadline through retries. If late or unknown, do not claim a match. Requote after material changes. No promise of live traffic or real dispatch is supported by the files.

## Commerce transaction boundaries

- **Issue token** in one transaction that creates the user, normalized restrictions and token record. Identical payloads must produce separate owners.
- **Change cart** under an owner-scoped lock. Read canonical dishes, validate the complete proposed cart, save lines and increment the version. Invalidate older previews. Concurrent operations use a consistent lock order and version checks.
- **Preview** reads a consistent cart and location, reruns policy and persists immutable terms. Approval decisions occur in separate short transactions. No database transaction waits for a human or provider.
- **Place** locks owner state, matching confirmation, cart and applicable policy inputs in that order. Recheck eligibility, totals, hours and consent. A high-value first decision persists a challenge only. Final approval atomically consumes the preview, writes order, lines and first event, closes the cart and records any retry key. A failed write rolls back all changes. [PostgreSQL locking reference](https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS)
- **Track or cancel** by owner and ID. The [lifecycle simulator](docs/ORDERS.md#states-and-cancellation) advances through PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED. Cancellation from either of the first two states ends in CANCELLED. The database journal supplies every event.

## Decision records

The target-system records below were proposed on 24 December 2026. Update status and record supersession here when the assessment resolves an assumption.

| ADR | Decision and reason | Alternative considered and consequence |
| --- | --- | --- |
| 001 | Share one Commerce implementation across HTTP and MCP. One backend policy handles every mutation | Separate MCP business logic would duplicate safety checks. A shared deployment couples release cadence |
| 002 | Retain stable IDs and relational constraints in PostgreSQL. Snapshot order lines and consent terms | Name-based deduplication loses variants. Snapshots add storage and require privacy controls |
| 003 | Superseded by 017. Originally proposed server-resolved opaque tokens for evaluation users. Each request maps to an isolated principal | Self-contained claims complicate immediate revocation and changes. Server resolution adds a lookup |
| 004 | Require independent user decisions against an immutable preview. Record a second one only above the threshold | A token returned by preview alone proves no user participation. A trusted interaction adds client integration work |
| 005 | Exclude untrusted descriptions from tools and provider context. Rank structured fields | Text screening alone can miss novel instructions. Exclusion limits descriptive search |
| 006 | Keep model providers behind a configurable adapter and agent ordering behind MCP. First-party human approvals use the protected REST interface as of ADR 034 | Credentials and human approval actions stay separate from the model |
| 007 | For real users, propose an explicit location and labeled travel estimate, with an unknown state when inputs are missing | A city centroid creates false precision. A real address may require another conversation turn |
