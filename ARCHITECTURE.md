# Twiggy Genie architecture · v1.0.0

**v1.0.0 · 26 December 2026.** Complete architectural reference for the Twiggy Genie food ordering platform, covering [API](docs/API.md), [discovery](docs/DISCOVERY.md), [cart](docs/CART.md), [checkout](docs/CHECKOUT.md), [live tracking](docs/ORDERS.md), [remote MCP](docs/MCP_SETUP.md), [Genie agent](docs/GENIE.md), [streaming](docs/STREAMING.md), [preferences](docs/PREFERENCES.md), [voice/multilingual](docs/VOICE.md), [group ordering](docs/GROUPS.md), and [security](docs/SECURITY.md).

## 1. System context diagram

```mermaid
flowchart LR
    Customer["Customer / Guest (Web & Voice)"] --> Web["Twiggy Web (Next.js)"]
    Host["Group Host & Participants"] --> Web
    Evaluator["External Evaluator / MCP Client"] --> API["Twiggy Backend + /mcp (FastAPI)"]
    Web -->|Same-origin HttpOnly proxy| API
    API <--> Provider["LLM Provider (Groq / Gemini / OpenRouter / NVIDIA / Ollama)"]
    API <--> DB[("PostgreSQL 16 (Local / Supabase / Neon)")]
    API <-.->|Optional semantic memory| Pinecone["Pinecone Inference & Serverless Vectors"]
    API -.->|Sanitized error hook| Monitor["HTTPS Error Webhook (optional)"]
    Worker["Order Lifecycle Worker"] <--> DB
```

## 2. Component diagram

```mermaid
flowchart TD
    subgraph Frontend["apps/web (Next.js App Router)"]
        Pages["Pages: /, /explore, /genie, /groups, /cart, /checkout, /orders, /profile, /trust, /status, /mcp-guide"]
        Voice["Web Speech API Controls (voice.tsx)"]
        Proxy["Allowlisted Proxy (/api/[...path]/route.ts)"]
        Pages --> Voice
        Pages --> Proxy
    end

    subgraph Backend["apps/backend (FastAPI + ASGI)"]
        MW["CORS, Correlation ID, Rate Limits, Error Handler"]
        REST["REST Routers: identity, discovery, cart, orders, tracking, chat, groups, memories, trust"]
        SSE["SSE Streams: chat/stream, orders/events, groups/events"]
        MCP["Streamable HTTP Server (/mcp, 22 tools)"]
        Agent["LangGraph Agent + Language Normalizer"]
        Services["Shared Commerce Services & Guardrails"]
        Sim["Order Simulator (embedded or python -m app.workers)"]
        MW --> REST & SSE & MCP
        Agent -->|Official Python MCP SDK| MCP
        REST & SSE & MCP --> Services
        Services --> DB[("PostgreSQL 16")]
        Sim --> DB
    end

    Proxy --> MW
```

## 3. Database ER diagram

Thirteen Alembic revisions (`0001`–`0013`) manage 33 RLS-protected tables (32 application tables plus `alembic_version`). Money is always stored as integer **paise**; internal PKs are UUIDs while catalog source IDs (`R001`, `D0001`) are preserved uniquely.

```mermaid
erDiagram
    users ||--|| user_profiles : has
    users ||--o{ auth_sessions : owns
    users ||--o{ account_tokens : verifies
    users ||--o{ addresses : owns
    users ||--o{ carts : owns
    users ||--o{ orders : places
    users ||--o{ conversations : owns
    cities ||--o{ restaurants : contains
    cities ||--o{ addresses : locates
    cuisines ||--o{ restaurants : categorizes
    restaurants ||--o{ dishes : serves
    dishes ||--o{ dish_allergens : declares
    allergens ||--o{ dish_allergens : tagged
    carts ||--o{ cart_items : contains
    carts ||--o{ checkout_confirmations : reviewed_by
    checkout_confirmations ||--o| orders : authorizes
    orders ||--o{ order_items : snapshots
    orders ||--o{ order_status_history : journals
    conversations ||--o{ messages : contains
    conversations ||--o{ tool_call_logs : audits
    conversations ||--o| conversation_summaries : summarized_as
    users ||--o{ user_memories : remembers
    users ||--o{ conversation_summaries : owns
    group_orders ||--o{ group_members : has
    group_orders ||--o{ group_invites : issues
    group_orders ||--o{ group_cart_items : holds
    group_orders ||--o{ group_checkout_requests : records
    group_members ||--o{ group_cart_items : owns
    group_orders |o--o| orders : placed_as
```

See [docs/DATABASE.md](docs/DATABASE.md) for full column lists, constraints, and triggers.

## 4. LangGraph workflow

```mermaid
flowchart TD
    Start((START)) --> Understand["understand (language normalize + voice guard + decision check)"]
    Understand -->|approval| Checkout["checkout (vault consume -> place_order)"]
    Understand -->|clarify| Respond["respond (localized template)"]
    Understand -->|turn| Extract["constraints -> merge"]
    Extract --> Clarify["clarify (ambiguity + unresolved checks)"]
    Clarify --> Plan["plan"]
    Plan --> Personal["personal (usual/history/prefs)"]
    Plan --> Discover["discover -> validate -> rank"]
    Plan --> Cart["cart (MCP edits)"]
    Plan --> Preview["preview (checked_cart -> preview_order)"]
    Plan --> Orders["orders (track / cancel)"]
    Personal & Discover & Cart & Orders --> Respond
    Preview --> Wait["wait (yield to HTTP host)"]
    Checkout --> Wait
    Wait --> Respond
    Discover & Cart & Preview & Checkout & Orders -.->|Failure / Ask| Recover["recover"] --> Respond
    Respond --> End((END))
```

All Commerce access goes exclusively through the authenticated Python MCP client (`tests/agent/test_safety.py::test_commerce_only_via_mcp` enforces this via AST inspection).

## 5. MCP request sequence

```mermaid
sequenceDiagram
    participant C as External Client or Genie Agent
    participant T as AuthenticatedMCP (/mcp)
    participant A as auth.authenticate()
    participant S as Shared Commerce Service
    participant DB as PostgreSQL

    C->>T: POST /mcp (Authorization: Bearer <token>)
    T->>T: Validate Host / Origin headers
    T->>A: Resolve principal from JWT + live session
    A->>DB: Verify unrevoked auth_session
    DB-->>A: Principal (owner user_id, diet, allergens, city)
    T->>S: Invoke typed tool handler (extra fields rejected)
    S->>DB: Lock rows, validate guardrails, commit
    DB-->>S: Validated result or Denied(Code)
    S-->>C: JSON tool result (isError=true on domain denial)
```

## 6. Checkout confirmation sequence

```mermaid
sequenceDiagram
    participant H as Trusted Host / UI
    participant S as Checkout Service
    participant DB as PostgreSQL

    H->>S: POST /api/orders/preview (or MCP preview_order)
    S->>DB: Lock profile -> cart -> catalog -> address, verify policies
    DB-->>S: Persist expiring snapshot + SHA-256 token digest
    S-->>H: Preview (confirmation_id, total_paise, expires_at)

    H->>S: POST /api/orders/place (stage 1, approve)
    S->>DB: Revalidate terms digest, hours, stock, prices
    alt total_paise <= 200,000
        S->>DB: Consume preview, insert Order + Items + Journal, rotate Cart
        S-->>H: Receipt (placed)
    else total_paise > 200,000
        S->>DB: Persist short-lived challenge digest (no Order created)
        S-->>H: Challenge (additional_confirmation_required)
        H->>S: POST /api/orders/place (stage 2, challenge_id + exact total_paise)
        S->>DB: Verify challenge + timestamp > confirmed_at, commit atomically
        S-->>H: Receipt (placed)
    end
```

## 7. Order lifecycle

```mermaid
stateDiagram-v2
    [*] --> PLACED: order committed (append-only trigger)
    PLACED --> ACCEPTED: deadline elapsed (default 15s)
    ACCEPTED --> PREPARING: deadline elapsed (default 30s)
    PREPARING --> OUT_FOR_DELIVERY: deadline elapsed (default 45s)
    OUT_FOR_DELIVERY --> DELIVERED: deadline elapsed (default 30s)
    PLACED --> CANCELLED: cancel_order (idempotent)
    ACCEPTED --> CANCELLED: cancel_order (idempotent)
    CANCELLED --> [*]
    DELIVERED --> [*]
```

## 8. Safety enforcement layers

1. **Transport & identity:** exact CORS allowlist, `Host`/`Origin` verification on `/mcp`, live DB session check on every REST/MCP/SSE call, per-IP PostgreSQL rate limiting, and `X-Twiggy: web` CSRF header + `SameSite=Strict` HttpOnly cookies on the browser proxy.
2. **Input & language boundary:** strict Pydantic schemas (`extra="forbid"`), integer paise conversion, Unicode digit normalization, negation preservation, and `input_mode="voice"` rejection inside `Incoming.decision`.
3. **Deterministic policy engine:** `food_policy` checks availability (`is_available is True`), diet compatibility, closed allergen vocabulary, declaration count parity, and cross-field metadata consistency.
4. **Transactional locking & PostgreSQL constraints:** deterministic lock order (`UserProfile → Cart/GroupOrder → Members → Items → Catalog`), version checks, `ck_orders_open_at_placement` trigger, `ck_checkout_confirmations_challenge`, `ck_checkout_confirmations_consumption`, and `ck_group_orders_challenge`.
5. **Prompt injection & secret isolation:** restaurant descriptions are deferred in ORM and omitted from MCP and LLM contexts; approval secrets stay outside model state; logs redact credentials and parameters; optional `ERROR_WEBHOOK_URL` sends metadata only.

## 9. Failure handling

- **LLM timeout or outage:** bounded `GENIE_TIMEOUT_SECONDS` (default 8 s); optional ordered `GENIE_FALLBACK_PROVIDERS` guarded by a shared closed→open→half-open `CircuitBreaker`, falling back cleanly to deterministic rule mode (`PROVIDER_UNAVAILABLE`).
- **Embedding or vector store outage:** Pinecone Inference/Serverless and NVIDIA NIM clients use a shared DNS-pinned `PinnedJsonClient` (60 s resolution cache, bounded JSON, half-open `CircuitBreaker`) strictly outside DB locks; reads fall back to PostgreSQL lexical search, and the worker retries settled `pending`/`failed` rows.
- **Lost placement response:** writes are never auto-retried by the agent (`OUTCOME_UNKNOWN`); clients recover exact outcomes via owner-scoped `checkout_requests` idempotency keys or order history.
- **SSE disconnects & restarts:** chat streams release their thread claim and retire stale approvals on disconnect; order/group SSE clients reconnect cleanly using `Last-Event-ID` or current `version`; crashed turns expire after 90 s.
- **Worker failures:** simulator batches run inside atomic transactions using `FOR UPDATE SKIP LOCKED`, rolling back cleanly on error and catching up from persisted deadlines on restart.
- **Database outage:** `/health` stays `200`, `/ready` returns `503` after `READINESS_TIMEOUT_SECONDS`.

## 10. Scalability considerations

- **Horizontal API scaling:** stateless JWTs + DB session checks + stateless `/mcp` + persisted conversation claims allow multiple API replicas.
- **Worker separation:** set `ORDER_WORKER_ENABLED=false` on API nodes and run dedicated `python -m app.workers` processes sharing work via `SKIP LOCKED`.
- **Connection pooling:** configurable `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS`, and `DB_SSL_MODE` for Supabase/Neon/PgBouncer.
- **Known scale bottlenecks:** move city-partition discovery ranking into indexed SQL when catalogs exceed the v1 500-dish-per-city size, and replace per-client SSE polling with PostgreSQL `LISTEN/NOTIFY` or a message broker at high subscriber counts.

## 11. Engineering tradeoffs

- **Polling SSE vs in-memory pub/sub:** polling PostgreSQL adds modest query load per subscriber, but guarantees durability, ordering, and multi-replica consistency without Redis.
- **Browser Web Speech API vs server STT:** avoids audio storage, privacy risk, and extra API keys, at the cost of browser/OS voice availability (especially Firefox and Bengali voices).
- **Single deployment for API + MCP:** guarantees one shared Commerce policy layer and low-latency loopback calls, trading independent release cadence.
- **Strict fail-closed metadata:** dishes with incomplete allergen counts or missing availability are blocked rather than assumed safe.
- **Dedicated `ordered` cart for group orders:** avoids touching `carts` schema or the host's active single-user cart while giving placed group orders full live tracking.

## Decision records (ADR summary)

| Range | Release | Key decisions |
| --- | --- | --- |
| 001–007 | Phase 0 | Shared Commerce policy across HTTP/MCP, UUIDs + source IDs, independent approvals, inert descriptions, configurable LLM adapters |
| 008–011 | v0.1.0 | Monorepo locks, separate `/health` & `/ready`, secret-safe DB URL builder, structured JSON logging |
| 012–016 | v0.2.0 | Integer paise, canonical JSON/CSV validation with byte archiving, lookup tables, transactional idempotent seeding |
| 017–022 | v0.3.0 | Rotating refresh sessions, credential-free isolated eval users, city mean coordinates, PG-backed rate limits |
| 023–027 | v0.4.0 | Same-dish filtering, deterministic ranking, shared PG opening-hours function, Haversine ETA |
| 028–032 | v0.5.0 | Unified cart service, allergen completeness distinction, owner locking, persistent tighter restrictions |
| 033–037 | v0.6.0 | Immutable review snapshots, > ₹2,000 challenge, atomic checkout transaction, HMAC retry ledger |
| 038–042 | v0.7.0 | Persistent lifecycle deadlines, `SKIP LOCKED` scheduler, append-only order journal, resumable SSE |
| 043–046 | v0.8.0 | Stateless Streamable HTTP `/mcp`, strict Pydantic schemas, cross-transport retry parity |
| 047–050 | v0.9.0 | Bounded LangGraph turns, semantic-only LLM proposals, Fernet-sealed approval vault, 90 s claims |
| 051–054 | v0.10.0 | HttpOnly same-origin web proxy, isolated guest browsing, local fonts/artwork |
| 055–058 | v0.11.0 | 16-event SSE chat stream, cross-tab cart invalidation, isolated live browser suite |
| 059–062 | v0.12.0 | Affirmative availability, compound exclusions, catalog replay, pytest-driven safety report |
| 063–067 | v0.13.0 | Isolated evaluation harness, dated pricing, preserved failed trials, query term cleanup |
| 068–071 | v0.14.0 | On-demand SQL preference inference, reset cutoff, atomic usual-meal MCP add |
| 072–075 | v0.15.0 | Multilingual pre-parser, Web Speech push-to-talk, voice approval rejection, fail-closed amounts |
| 076–079 | v0.16.0 | Dedicated group tables, SHA-256 invite digests, deterministic locking, live group SSE sync |
| 080–083 | v1.0.0 | Multi-stage `Dockerfile.prod`, managed `POSTGRES_URL` + pooling + TLS, standalone `app.workers`, sanitized HTTPS error hook |
| 084–085 | Submission rehearsal | Milder replacement through MCP and direct connections to the public API |
| 086–087 | v1.0.0 (`0010`–`0011`) | Group checkout idempotency ledger (`group_checkout_requests`), single-use SHA-256 `account_tokens`, periodic eval TTL cleanup, optional ETA road factor |
| 088 | Contest rehearsal | Separate paired language tests, live inference checks and observed order state from the 40 source cases |
| 089 | v0.17.0 (`0012`–`0013`) | Pinned `search_path` on `reject_manual_history()` (`0012`), nonce CSP, webhook DNS pinning, session cap (`20`), owner-scoped `user_memories` + `conversation_summaries` (RLS, `0013`), optional Pinecone Inference/Serverless + NVIDIA NIM embeddings (shared namespace, HMAC `owner_hash`, zero PII metadata, out-of-lock calls, lexical fallback), confirmation-gated `apply_profile_preference`, 22 MCP tools, recency/day/streak ranking with `reasons` |
| 090 | Audit hardening | `Chennai` parity in `memory_parser`, multilingual soft-memory safety terms, `UserProfile`-locked 200-row LRU pruning, newest-first summary tie-break, standalone worker Pinecone cleanup & pending-vector retry sweep, shared half-open `CircuitBreaker` + DNS-cached `PinnedJsonClient`, optional `MEMORY_OWNER_HASH_SECRET`, and proxy `499 REQUEST_ABORTED` distinction |

### 084. Resolve a milder replacement in two steps

A descriptive swap can identify several cart lines and several alternatives. Ask which line first if needed. Read the menu through authenticated MCP and offer eligible milder dishes that fit the current quantity and remaining budget. A selection authorizes only a version-checked replacement. Commerce revalidates the write and retains checkout authority.

### 085. Keep the public API origin explicit

External clients request tokens and connect to Streamable HTTP directly on Render. The web application uses its narrow cookie proxy on Vercel. A direct connection avoids sending MCP bearer credentials through the web host. This requires publishing both addresses and allowing for free-instance startup time.

### 086. Separate receipts, scenario previews and regression evidence

Personal certificates require a personal checkout snapshot with recorded dietary restrictions and budget fields. A group review carries member-specific checks and cannot supply a personal certificate. The Safety Lab runs a hypothetical policy decision without a write. Only the active scenario can display its verdict. The saved regression totals come from the executable safety register bundled with that release. They do not measure the current availability of checkout or inference.

### 087. Bound inference retries and require consent for alternatives

Only connection establishment failures permit a single additional inference attempt. The same deadline bounds both attempts. A mixed search rejection cannot establish that closing hours explain the whole result. Offer a new search and require explicit permission before broadening the dish or cuisine. Old approvals never carry over. The separate catalog feasibility check cannot feed the graph or alter grading.

### 088. Keep the language comparison independent

The [rehearsal](evals/rehearsal.py) runs the same prompts against rules and one configured model, each on isolated PostgreSQL. Only diner messages reach the agent. The observer checks MCP calls, persisted lines and order counts without providing answers. Results live outside the official archive so failed-only reruns and the 40-case denominator stay unchanged. The [deployment check](scripts/verify_deployment.py) uses separate synthetic hosts for chat and checkout. It verifies inference on one request and checks the two-stage protocol independently of the model.
