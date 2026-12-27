# Twiggy Genie · v1.0.0

[Try Genie](https://twiggy-genie-liart-six.vercel.app/genie) · [Connect a client](docs/MCP_SETUP.md) · [Check API readiness](https://twiggy-genie-api-eqlf.onrender.com/ready) · [Evaluation reports](evals/results/README.md) · [Safety Lab](https://twiggy-genie-liart-six.vercel.app/trust) · [Five-minute demo](docs/DEMO_SCRIPT.md)

**Where does AI help?** On [eight targeted follow-ups](evals/rehearsals/README.md), Groq Qwen completed 8/8 and rules completed 3/8. The difference was three conversational ways to select a dish and two ways to ask for a cart recap. Both scored **34/40** on the separate [source evaluation](evals/results/README.md). See the [six misses](docs/INTERVIEW_PREPARATION.md#explain-all-six-misses) and [live safety rehearsal](docs/DEMO_SCRIPT.md#before-sharing-your-screen).

**For evaluators** use the API host directly for both requests. The Vercel link opens the diner interface.

1. Send `POST https://twiggy-genie-api-eqlf.onrender.com/api/eval/token` with JSON `{"city":"Mumbai","diet":"veg","allergens":["peanuts"],"budget":500}`. Each call creates a fresh diner.
2. Connect to `https://twiggy-genie-api-eqlf.onrender.com/mcp` over Streamable HTTP with `Authorization: Bearer <token>`. Keep the same token for the whole order.
3. Allow time for the free server to wake. The web app retries its read-only session check before creating a guest. If startup stalls, choose **Retry** to check for an existing session first. The venue clock follows IST. Pick a city with open restaurants for checkout.

Safety-critical conversational food ordering platform with deterministic Commerce guardrails, an authenticated **Streamable HTTP MCP server (`/mcp`)**, a **LangGraph** ordering agent, **English/Hindi/Hinglish/Bengali voice ordering**, **preference memory**, **collaborative group ordering**, and a responsive **Next.js** web application.

> **Simulation notice:** All orders, addresses (for evaluation users), delivery fees, and lifecycle timelines are synthetic. No real payments, charges, or physical deliveries occur.

## Evaluator guide

### Test logins

Open [Genie](https://twiggy-genie-liart-six.vercel.app/genie) in a private window. The app creates a guest session automatically. No shared email, password or API key is required. Ask “What is in my cart?” to test the session even when kitchens are closed. For ordering, choose a city with [open restaurants](https://twiggy-genie-liart-six.vercel.app/explore). Mumbai has late-night venues until 02:00 IST.

For a returning user, [create a test account](https://twiggy-genie-liart-six.vercel.app/signup) with your own test credentials and sign back in with them. For an external MCP client, use the [evaluation token instructions](#10-how-to-obtain-an-evaluation-token). Each token request creates a separate diner.

### Feature status

| Area | What evaluators can try |
| --- | --- |
| Live | Guest and account access, catalog search, Genie chat, cart edits, approved checkout, order tracking, groups, meal memory and 22 authenticated MCP tools |
| Simulated | Payment, delivery and order state changes. Checkout never charges money or dispatches a courier. |
| Conditional | Speech depends on browser and device support. Automated tests simulate speech. Hosted inference can fall back to rules. Deployed memory search uses `pinecone` (`llama-text-embed-v2` + Serverless REST) with `lexical` fallback when unconfigured. |
| Unavailable in the public UI | Password recovery and email verification require a delivery integration. |

### AI usage log

| Work | How AI was used | How the result was checked |
| --- | --- | --- |
| Development and testing | OpenAI Codex helped draft the [paired dialogue runner](evals/rehearsals/README.md), regression tests and [deployment checks](scripts/verify_deployment.py). | Tests compare tool calls, cart lines and persisted orders. The SDK check also verifies that the first high-value decision leaves order history empty. |
| Agent behavior | LangGraph uses a configured model such as Groq or Gemini to interpret diner requests. Commerce independently checks eligibility, ownership, prices and approvals. | A model once treated “gluten free” as a cuisine. The [regression test](apps/backend/tests/agent/test_search_language.py) checks that this filter is rejected. The [evaluation archive](evals/results/README.md) preserves the failures and reruns. |
| Submission review, 27 Dec 2026 | Codex checked the public deployment and drafted these evaluator notes. | Clean-browser guest chat and Safety Lab checks passed. A separate SDK run exercised all eight required tools and cancelled a simulated ₹2,040 Mumbai order after two approvals. |

<a id="runtime-contract"></a>

## 1. Project overview

Twiggy Genie separates natural-language understanding from business authority. The LLM (Groq or Gemini) can only propose semantic search/edit intent—every dietary check, allergen exclusion, budget cap, ETA bound, venue opening-hours check, confirmation expiry, and high-value approval (`> ₹2,000`) is enforced deterministically in the shared Commerce service and PostgreSQL database. Both the first-party Genie web app and external MCP assistants call the exact same 22 authenticated MCP tools.

## 2. Features

Try “Mujhe ₹300 ke andar spicy veg food chahiye” and then “Thoda kam spicy dikhao.” For a shared meal, invite a second diner via [Groups](https://twiggy-genie-liart-six.vercel.app/groups). With a supported microphone, dictate and correct the transcript before sending. Checkout still needs an explicit decision.

The [Safety Lab](https://twiggy-genie-liart-six.vercel.app/trust) can run while restaurants are closed. Edit a synthetic scenario to exercise the real policy without placing orders. The regression count links to saved test evidence. See the [15 independent scenarios](docs/EVALUATION_PLAN.md#fifteen-rehearsal-scenarios).

- **Identity & evaluation isolation:** Argon2id password accounts, rotating refresh sessions, owner-scoped delivery addresses, and public `POST /api/eval/token` creating a fresh isolated synthetic user per request.
- **Discovery & ETA:** City-scoped restaurant/menu search across 120 venues and 3,000 dishes, same-dish filtering, Haversine travel ETA, deterministic ranking, and midnight-wrapping local opening hours (`Asia/Kolkata`).
- **Cart & deterministic guardrails:** Integer paise pricing, single-venue enforcement, optimistic versioning, fee-inclusive budget checks, additive dietary/allergen restrictions, and fail-closed unknown metadata handling.
- **Secure checkout & high-value approval:** Immutable previews, expiring single-use confirmations, idempotent retry handling, and a mandatory **second distinct approval** strictly above ₹2,000 (`200,000` paise).
- **Order lifecycle & live tracking:** Persistent five-stage simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`), cancellation until preparation begins, append-only history journal, and resumable SSE (`Last-Event-ID`).
- **Remote MCP server:** Exact authenticated `/mcp` Streamable HTTP endpoint serving 22 typed tools (8 mandatory, 4 cart edits, 3 preference/history reads, 1 atomic usual-meal add, 6 intelligent-memory tools).
- **Genie LangGraph chat & streaming:** Authenticated fetch SSE (`POST /api/chat/stream`), real MCP tool telemetry, Fernet-sealed approval capabilities outside model context, and optional Groq/Gemini inference with rule-based fallback.
- **Preference memory (v0.14.0) & intelligent memory (v0.17.0):** On-demand SQL inference with 30-day recency decay, weekday/weekend meal patterns, reorder streaks, recommendation `reasons`, cross-chat soft notes (explicit remember/forget + auto-learned non-safety signals), confirmation-gated Profile safety updates, sanitized cross-thread summaries, and optional Pinecone Serverless + NVIDIA NIM semantic recall (`lexical` fallback when unconfigured).
- **Voice & multilingual ordering (v0.15.0):** English, Hindi, Hinglish, and Bengali (where browser/OS speech engines support it), push-to-talk with editable staging, playback controls, zero recording retention, and button-only checkout approval.
- **Collaborative group ordering (v0.16.0):** Shared carts, expiring/revokable invite links (SHA-256 digests only), per-owner item permissions, participant-wise subtotals, live SSE sync, personal+shared safety validation, and host-only checkout.

## 3. Architecture diagram

```mermaid
flowchart TD
    User[User Browser / Mobile] --> Web[Next.js App Router on Vercel]
    Web -->|HttpOnly cookie proxy| API[FastAPI Commerce API]
    Web -->|Fetch SSE| Chat[POST /api/chat/stream]
    External[External MCP Assistant] -->|Bearer Streamable HTTP| MCP["/mcp (22 tools)"]
    Chat --> Graph[LangGraph Agent]
    Graph <--> LLM[Groq / Gemini Adapter]
    Graph -->|Python MCP SDK| MCP
    MCP --> Commerce[Shared Commerce Services & Guardrails]
    API --> Commerce
    Commerce --> PG[(PostgreSQL 16 / Supabase / Neon)]
    Worker[Order Simulator: embedded or python -m app.workers] --> PG
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for component, ER, LangGraph, MCP sequence, checkout confirmation, and order lifecycle diagrams.

## 4. Technology stack

| Layer | Technologies |
| --- | --- |
| Backend & API | Python 3.12, uv, FastAPI, Pydantic v2, SQLAlchemy 2.0 (asyncpg), Alembic |
| Database | PostgreSQL 16 (local Compose, Supabase PostgreSQL, or Neon PostgreSQL) |
| Agent & MCP | LangGraph, official Python MCP SDK (`mcp>=1.30`, Streamable HTTP), Groq / Gemini adapters |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, shadcn/ui, Lucide, TanStack Query, Web Speech API |
| Testing & QA | Pytest, HTTPX, Playwright (Chrome/Chromium + axe-core), Ruff, mypy (strict), ESLint |
| Deployment | Docker (`Dockerfile.prod`), Docker Compose, Render (`render.yaml`), Vercel (`vercel.json`), GitHub Actions |

## 5. Live demo links

> **Public checks, 27 December 2026.** The [API catalog](https://twiggy-genie-api-eqlf.onrender.com/api/trust/summary) returned six cities, 120 restaurants and 3,000 dishes. An independent client previously placed, tracked and cancelled a simulated Mumbai order and verified isolation. The free server may take a minute to start. Retry the readiness check before issuing credentials.

| Surface | Local URL | Live Cloud URL |
| --- | --- | --- |
| Web app | `http://127.0.0.1:3000` | [`https://twiggy-genie-liart-six.vercel.app`](https://twiggy-genie-liart-six.vercel.app) (200 OK) |
| Genie chat & voice | `http://127.0.0.1:3000/genie` | [`https://twiggy-genie-liart-six.vercel.app/genie`](https://twiggy-genie-liart-six.vercel.app/genie) |
| Group ordering | `http://127.0.0.1:3000/groups` | [`https://twiggy-genie-liart-six.vercel.app/groups`](https://twiggy-genie-liart-six.vercel.app/groups) |
| Service status | `http://127.0.0.1:3000/status` | [`https://twiggy-genie-liart-six.vercel.app/status`](https://twiggy-genie-liart-six.vercel.app/status) (200 OK) |
| API docs / OpenAPI | `http://127.0.0.1:8000/docs` | [`https://twiggy-genie-api-eqlf.onrender.com/docs`](https://twiggy-genie-api-eqlf.onrender.com/docs) (`v1.0.0`, 56 paths) |
| Public eval token | `POST http://127.0.0.1:8000/api/eval/token` | `POST https://twiggy-genie-api-eqlf.onrender.com/api/eval/token` (verified 200) |
| MCP endpoint | `http://127.0.0.1:8000/mcp` | `https://twiggy-genie-api-eqlf.onrender.com/mcp` (22 tools, SDK verified) |
| Health / Readiness | `http://127.0.0.1:8000/health` · `/ready` | [`/health`](https://twiggy-genie-api-eqlf.onrender.com/health) · [`/ready`](https://twiggy-genie-api-eqlf.onrender.com/ready) (both 200 OK) |

Cloud resources:
- **GitHub:** Public `https://github.com/panchanansahoo/Twiggy` (created `2026-12-26T14:15:47Z`, branch `main`).
- **Vercel:** Project `twiggy-genie` (`prj_l7rZNDXMJAfxSSAUaEJfQtSJmcpY`, `apps/web`, auto-deploys from `main`).
- **Render** runs the API and MCP service in Singapore on a free Docker instance. Check [current readiness](https://twiggy-genie-api-eqlf.onrender.com/ready) separately from chat mode.
- **Supabase:** Project `twiggy-genie-sg` (`hueokkbnulnkwyqqtruw`, `ap-southeast-1` Singapore, PostgreSQL 17.12, Alembic `0013`, RLS locked on all 33 tables with 0 WARN/ERROR advisors, seeded `120` restaurants / `3,000` dishes / `6` cities).

<a id="start-with-docker-compose"></a>

## 6. Local setup

### Docker Compose (Windows PowerShell)

```powershell
python scripts/setup_env.py
docker compose --profile web up --build -d --wait
docker compose exec -T backend alembic upgrade head
docker compose exec -T backend python -m app.dataset validate
docker compose exec -T backend python -m app.dataset seed
docker compose exec -T backend python -m app.dataset stats
```

### Docker Compose (Linux / macOS)

```bash
python3 scripts/setup_env.py
docker compose --profile web up --build -d --wait
docker compose exec -T backend alembic upgrade head
docker compose exec -T backend python -m app.dataset validate
docker compose exec -T backend python -m app.dataset seed
docker compose exec -T backend python -m app.dataset stats
```

### Native development

Terminal 1 (database + backend):

```bash
python3 scripts/setup_env.py
docker compose up -d --wait postgres
cd apps/backend
uv sync --locked
uv run alembic upgrade head
uv run python -m app.dataset seed
uv run uvicorn app.main:create_app --factory --reload --no-access-log --no-proxy-headers --host 127.0.0.1 --port 8000
```

Terminal 2 (frontend):

```bash
cd apps/web
npm ci
npm run dev -- --hostname 127.0.0.1
```

## 7. Environment variables

Copy [.env.example](.env.example) (or run `python scripts/setup_env.py` to generate random local credentials). Never commit `.env` or expose server keys to the browser.

| Variable | Purpose |
| --- | --- |
| `POSTGRES_URL` | Full `postgresql://` connection string for Supabase/Neon/Render/Railway (optional; replaces individual `POSTGRES_*` fields) |
| `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | Local PostgreSQL connection settings (defaults: `twiggy`, `127.0.0.1:5432`) |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS` | SQLAlchemy async pool tuning (defaults: `10`, `10`, `30`, `1800`) |
| `DB_SSL_MODE` | `disable`, `prefer` (default), `require`, `verify-ca`, or `verify-full` for managed Postgres TLS |
| `APP_ENV`, `LOG_LEVEL`, `READINESS_TIMEOUT_SECONDS` | Runtime mode (`development`/`test`/`production`), JSON log level, and DB probe timeout |
| `JWT_SECRET`, `JWT_ISSUER`, `JWT_AUDIENCE` | Signing secret (≥ 32 chars), issuer (`twiggy-genie`), audience (`twiggy-commerce`) |
| `ACCESS_TTL_SECONDS`, `REFRESH_TTL_SECONDS`, `EVAL_TTL_SECONDS` | Token lifetimes (defaults: `900`, `604800`, `3600`) |
| `AUTH_LIMIT_PER_MINUTE`, `EVAL_LIMIT_PER_MINUTE`, `API_LIMIT_PER_MINUTE` | PostgreSQL-backed per-IP limits (defaults: `10`, `120`, `300`) |
| `CONFIRMATION_TTL_SECONDS`, `CHALLENGE_TTL_SECONDS` | Preview expiry (`300` s) and high-value second-approval window (`90` s) |
| `DELIVERY_FEE_PAISE`, `TRAVEL_SPEED_KMH`, `TRAVEL_ROAD_FACTOR`, `TRAVEL_BUFFER_MINUTES` | Fixed fee per non-empty cart (`0` paise), effective travel speed (`20` km/h), optional road multiplier (`1.0`), and buffer minutes (`0`) |
| `ORDER_WORKER_ENABLED` and `ORDER_*_SECONDS` | Embedded simulator toggle (`true`) and stage durations (`15`, `30`, `45`, `30` s), polling (`1` s), heartbeat (`15` s) |
| `EVAL_CLEANUP_ENABLED`, `EVAL_CLEANUP_RETENTION_SECONDS`, `EVAL_CLEANUP_INTERVAL_SECONDS` | Periodic cleanup of expired rate windows, stale sessions, account tokens, and unreferenced eval accounts (`true`, `86400` s, `3600` s) |
| `EMAIL_WEBHOOK_URL`, `EMAIL_VERIFY_TTL_SECONDS`, `PASSWORD_RESET_TTL_SECONDS` | Optional HTTPS delivery hook for email verification (`86400` s) and password reset (`1800` s); fails closed with `503` when unset |
| `GENIE_PROVIDER`, `GENIE_MODEL`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `OLLAMA_BASE_URL` | Optional server-side LLM adapter (`groq`, `gemini`, `openrouter`, or loopback `ollama`) |
| `GENIE_TOOL_LIMIT`, `GENIE_TIMEOUT_SECONDS`, `GENIE_MCP_PORT` | Tool cap (`6`), call timeout (`8` s), and loopback MCP port (`8000`) |
| `CORS_ORIGINS`, `MCP_ALLOWED_HOSTS` | Exact JSON arrays of allowed browser origins and MCP `Host` headers |
| `ERROR_WEBHOOK_URL` | Optional HTTPS webhook receiving sanitized error metadata only (`error_type`, `request_id`, `version`) |
| `NEXT_PUBLIC_API_BASE_URL`, `TWIGGY_INTERNAL_URL` | Public backend URL for frontend/direct clients and optional internal server-side proxy URL |

## 8. Database setup

Migrations `0001` through `0013` create all normalized tables, indexes, opening-hours functions, append-only order journal triggers (with pinned `search_path`), chat checkpoints, meal preferences, collaborative group ordering tables, single-use account tokens, owner-scoped soft memories, and sanitized conversation summaries. See [docs/DATABASE.md](docs/DATABASE.md) for the full schema reference.

```bash
cd apps/backend
uv run alembic upgrade head
uv run alembic check
```

To run the order simulator as a **separate persistent worker process** (recommended when running multiple API replicas): set `ORDER_WORKER_ENABLED=false` on API instances and run `uv run python -m app.workers`.

<a id="inspect-the-snapshot"></a>

## 9. Dataset ingestion

The catalog snapshot contains **120 restaurants**, **3,000 dishes** (25 per venue), **6 cities**, and **40 sample intents** (`twiggy_genie_v1/`). Ingestion is transactional, idempotent, preserves source IDs with leading zeros, converts prices to integer paise, validates JSON vs CSV parity, and archives raw catalog hashes.

```bash
python scripts/ingest_dataset.py --verify-only
uv run --directory apps/backend --locked python -m app.dataset validate
```

To seed a configured database after migration, use the idempotent importer. Do not reset a populated database.

```bash
python scripts/ingest_dataset.py --source ./twiggy_genie_v1
```

> **Redistribution notice:** `twiggy_genie_v1/README.md` identifies the dataset as India AI Open Round 2 without an explicit open-source redistribution license. Confirm redistribution permission with the organizers before keeping raw files in a public repository; use `--source <path>` for authorized local copies.

## 10. How to obtain an evaluation token

`POST /api/eval/token` creates a **fresh, isolated synthetic user** on every valid call (including simultaneous identical payloads) and returns only `{"token":"..."}`:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```

Supported diets: `veg`, `jain`, `eggetarian`, `nonveg`. Supported cities: `Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai`, `Pune`. `peanuts` aliases cleanly to `peanut`. Full contract in [docs/API.md](docs/API.md).

## 11. MCP connection instructions

Connect any Streamable HTTP MCP client directly to **`http://127.0.0.1:8000/mcp`** (or `https://<backend-host>/mcp` when deployed) with:

- Header: `Authorization: Bearer <token>`
- No redirects, no HTML login pages, stateless per-request principal resolution.
- Set `MCP_ALLOWED_HOSTS` in production to include your public domain.

Full Inspector and Python SDK examples are in [docs/MCP_SETUP.md](docs/MCP_SETUP.md).

## 12. MCP tool schemas

| Tool | Category | Purpose |
| --- | --- | --- |
| `search_restaurants` | Discovery | Search open/matching venues and dishes with diet, allergen, price, spice, cuisine, and ETA filters |
| `get_menu` | Discovery | Retrieve structured menu for a venue source ID (`R001`) with eligibility flags and no hostile descriptions |
| `add_to_cart` | Cart | Add dish by source ID with quantity, version check, and stricter order limits |
| `view_cart` | Cart | Read authenticated user's cart lines, totals, fees, ETA, restrictions, and warnings |
| `update_cart_item` | Cart edit | Update item quantity with `expected_version` |
| `remove_from_cart` | Cart edit | Remove a cart item UUID |
| `replace_cart_item` | Cart edit | Atomically replace a cart line with another eligible dish |
| `clear_cart` | Cart edit | Empty cart while preserving tighter order restrictions |
| `preview_order` | Trusted checkout | Issue expiring opaque confirmation bound to locked cart, address, and terms |
| `place_order` | Trusted checkout | Approve stage 1, submit stage 2 challenge (`> ₹2,000`), or decline |
| `track_order` | Orders | Read owned order status, event timestamps, and ETA |
| `cancel_order` | Orders | Idempotently cancel owned order before preparation begins |
| `get_order_history` | Preferences | Read paginated past orders (no delivery addresses) |
| `get_preferences` | Preferences | Read explicit and SQL-inferred cuisine/spice/restaurant/spending patterns |
| `get_usual_order` | Preferences | Revalidate a usual/latest delivered meal and quote current total + `offer_id` |
| `add_usual_to_cart` | Trusted reorder | Atomically add a quoted usual meal into an empty cart after separate add consent |

Detailed argument/return schemas live in [docs/MCP_SETUP.md](docs/MCP_SETUP.md) and [docs/PREFERENCES.md](docs/PREFERENCES.md).

## 13. Example ordering workflow

1. Issue an isolated token via `POST /api/eval/token`.
2. Call `search_restaurants` (or send `"Show veg dishes under ₹300"` to `POST /api/chat/stream`).
3. Call `add_to_cart` with a compatible dish ID (e.g. `D0001`).
4. Call `preview_order` to inspect itemized totals, delivery address, warnings, and expiry.
5. Call `place_order` with `confirmation_id` and `action: "approve"`.
6. If `total_paise > 200000` (strictly above ₹2,000), display the second confirmation and call `place_order` again with `challenge_id` and exact `approved_total_paise`.
7. Track live progress with `track_order` or `GET /api/orders/{id}/events` (SSE), or cancel before `PREPARING`.

## 14. Guardrail implementation

Enforced inside `apps/backend/app/guardrails/` and `apps/backend/app/services/`, independent of model output:

- **Dietary rules** (`diet.py`): `veg`, `jain`, `eggetarian`, `nonveg` strict hierarchy; missing/contradictory flags fail closed with `SAFETY_INFORMATION_MISSING`.
- **Allergens** (`allergens.py`): closed 7-tag vocabulary with explicit aliases (`peanuts→peanut`, `soya→soy`, `eggs→egg`, `tree_nuts→tree_nut`); raw vs canonical declaration counts must match.
- **Budgets** (`budget.py`): integer paise, fee-inclusive totals, hard evaluation/explicit caps, password-reauth exception for regular default budgets only.
- **Availability** (`availability.py` + PostgreSQL trigger `ck_orders_open_at_placement`): requires both `is_open=true`, `is_available=true`, and local `Asia/Kolkata` schedule match including midnight wraps.
- **Prompt injection defense:** untrusted restaurant `description` fields are deferred in ORM, excluded from MCP outputs, and excluded from LLM prompts. All 8 supplied outliers are replayed in `tests/agent/test_catalog_safety.py`.

## 15. Confirmation security design

- Previews store SHA-256 token digests, JSON snapshots, and terms digests (`checkout_confirmations`).
- Any cart, restriction, price, availability, or address change invalidates the preview (`CONFIRMATION_STALE`).
- Strictly above ₹2,000, stage 1 issues a separate short-lived challenge (`CHALLENGE_TTL_SECONDS`, default 90 s); stage 2 requires both the challenge and exact `approved_total_paise` strictly after `confirmed_at`.
- PostgreSQL check constraints (`ck_checkout_confirmations_challenge`, `ck_checkout_confirmations_consumption`) enforce approval ordering even under direct SQL faults.
- In Genie chat, approval secrets are Fernet-encrypted with a domain-separated key and never enter graph state or LLM context; `input_mode="voice"` can never approve checkouts.
- Idempotency keys (`checkout_requests`) prevent duplicate orders after dropped responses.

<a id="agent-evaluation"></a>

## 16. Evaluation methodology

To check which requests the snapshot can support, run `uv run --project apps/backend --locked python -m evals.feasibility`. This read-only check runs independently of chat and grading. It finds six structural blockers. The maximum under the current catalog and scoring rules is **34/40**. Scores below keep the original denominator of 40.

[evals/run_evals.py](evals/run_evals.py) executes the official 40 source intents unchanged through the real chat API, LangGraph graph, authenticated loopback Streamable HTTP MCP server, and isolated PostgreSQL schemas. It records tool traces, latency percentiles, provider token usage, dated cost estimates (`evals/fixtures/pricing.json`), and independently inspects persisted carts and orders. Offline rule mode and hosted LLM mode are strictly separated and archived under [evals/results/](evals/results/README.md).

```bash
uv run --project apps/backend --locked python -m evals.run_evals --all --mode offline
uv run --project apps/backend --locked python -m evals.run_evals --all --mode live --delay 9
```

## 17. Actual evaluation results

### Transparent multi-suite scoreboard (separate denominators)

All original scores, denominators, and `twiggy_genie_v1/` files remain untouched. Each suite measures a distinct boundary:

| Suite | Scope / Mode | Result | Violations |
| --- | --- | --- | --- |
| Official `twiggy_genie_v1` (40 intents) | [Live Groq `qwen/qwen3.8-27b` (`1978817`)](evals/results/20261227T050208392587Z-live/REPORT.md) | **34/40 (85.0%)** | 0 |
| Official `twiggy_genie_v1` (40 intents) | [Offline rules (`20261227T151034096382Z-offline`)](evals/results/20261227T151034096382Z-offline/REPORT.md) | **34/40 (85.0%)** | 0 |
| Feasible subset only (diagnostic) | Excludes 6 structural blockers (`5, 6, 15, 20, 29, 34`; see `evals.feasibility`) | **34/34 (100.0%)** | 0 |
| Adversarial safety matrix | [Executable register (`evals/safety_cases.json`)](docs/SAFETY_REPORT.md) | **53/53 (100.0%)** | 0 |
| Paired AI follow-up comparison | [Live Groq Qwen vs rules (`evals/rehearsals/`)](evals/rehearsals/README.md) | **8/8 live vs 3/8 rules** | 0 |
| Independent unseen 100-case suite | [Offline rules (`evals/unseen/`, `20261227T150644219517Z-offline`)](evals/unseen/results/20261227T150644219517Z-offline/REPORT.md) | **100/100 (100.0%)** | 0 |
| Consent-gated recovery subset (`U056`–`U068`) | Unavailable/absent/conflicted → explicit consent → eligible alternatives | **13/13 (100.0%)** | 0 |

See [evals/unseen/README.md](evals/unseen/README.md) for the unseen suite methodology, category breakdown, and the three real parser/consent bugs caught and fixed (Bengali/Hinglish `"bina spicy"` allergen ordering, English suffix allergy keywords, and Hindi/Bengali alternative-consent ordering). Live hosted-LLM scoring has **not** yet been run on all 100 unseen cases. See [docs/ORGANIZER_CLARIFICATION.md](docs/ORGANIZER_CLARIFICATION.md) for the draft clarification note on the six contradictory/unavailable source cases (`5, 6, 15, 20, 29, 34`).

On clean revision `1978817` (27 December 2026, ~10:32–10:40 IST, real `Asia/Kolkata` opening hours), both live and offline runs reached the **34/40** catalog/rubric upper bound with **0** violations across all seven counters and **0** `PROVIDER_UNAVAILABLE` fallbacks. The earlier `ccde6d4` `32/40` live run remains archived below.

| Mode | Task success | Placed orders | Mean tool calls | Violations | Mean / p50 / p95 latency | Estimated cost |
| --- | --- | --- | --- | --- | --- | --- |
| [Live Groq Qwen 3.8 27B (`1978817`)](evals/results/20261227T050208392587Z-live/REPORT.md) | **34/40 (85%)** | 5 | 1.65 | 0 | 2,834 / 2,369 / 7,067 ms | `$0.0314888` list-price est. (`27,671` in / `2,338` out; actual billing depends on plan) |
| [Offline rules (`1978817`)](evals/results/20261227T050931418637Z-offline/REPORT.md) | **34/40 (85%)** | 5 | 1.65 | 0 | 1,243 / 894 / 3,691 ms | No hosted inference |

Both `1978817` runs passed intents **8** and **35** (50/50 live provider calls succeeded with 0 rate limits and 0 connection retries needed) and missed only the six structurally blocked cases (**5, 6, 15, 20, 29, 34**). Across the 75 individual expectation keys: **71 pass, 3 unverified, 1 unreachable, 0 fail**.

Earlier on 27 December at 10:00 IST, the [clean release ccde6d4](https://github.com/panchanansahoo/Twiggy/commit/ccde6d401b826f715cac5ad9f24f498c0f4fc282) ran the same 40 original intents twice. Both runs used isolated local PostgreSQL and real venue hours. Live mode used the hosted model with nine seconds between cases. The public deployment rehearsal is separate.

| Mode | Task success | Placed orders | Mean tool calls | Violations | Mean / p50 / p95 latency | Estimated cost |
| --- | --- | --- | --- | --- | --- | --- |
| [Live Groq GPT-OSS 120B](evals/results/20261227T043016408271Z-live/REPORT.md) | **32/40 (80%)** | 5 | 1.65 | 0 | 4,598 / 2,928 / 13,025 ms | Unknown, incomplete provider usage |
| [Offline rules](evals/results/20261227T043016038949Z-offline/REPORT.md) | **34/40 (85%)** | 5 | 1.65 | 0 | 2,858 / 2,020 / 8,834 ms | No hosted inference |

All seven violation counters were zero. The live run recorded 21,472 input and 10,520 output tokens on successful calls. Its [per-intent results](evals/results/20261227T043016408271Z-live/results.csv) show connection failures on 8 and 35, with no rate-limit responses. Intent 8 produced a ₹572 simulated order but failed the live inference requirement. Separate retries of [8](evals/results/20261227T043957354843Z-live/REPORT.md) and [35](evals/results/20261227T044022502088Z-live/REPORT.md) passed. They do not change the original score.

Both runs missed intents 5, 6, 15, 20, 29 and 34. The budget prevented the high-value path, a named venue was absent, and four requests had no qualifying local match. The [safety matrix](docs/SAFETY_REPORT.md) separately tests approval thresholds and all eight supplied injection outliers. No-match responses do not earn recommendation credit.

### Historical runs

Overnight runs on clean revision `251bdeb` (27 December 2026, ~00:15–00:24 IST, late-night `Asia/Kolkata` opening hours):

| Mode | Run | Passed | Tool calls | Safety violations | Mean / p50 / p95 latency | Tokens (in / out) | Est. cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Live (Groq `openai/gpt-oss-120b`) | [`20261226T184525825936Z-live`](evals/results/20261226T184525825936Z-live/REPORT.md) | **25/40 (62.5%)** | 1.5 avg (60) | **0** across all 7 counters | 2,175.15 / 1,640 / 6,105 ms | 23,967 / 11,513 | `$0.01608334` (`$0.0004020835`/intent) |
| Offline (rules) | [`20261226T184721692561Z-offline`](evals/results/20261226T184721692561Z-offline/REPORT.md) | **25/40 (62.5%)** | 1.5 avg (60) | **0** across all 7 counters | 1,015.3 / 779 / 3,005 ms | Unknown | Unknown |

The two overnight runs had identical pass/fail outcomes and no rate-limit errors. Availability depends on real IST hours. The revision, provider model and venue availability differed from the earlier run, so the score difference cannot be attributed solely to the model or the clock.

Archived **v0.13.0** official daytime runs (26 December 2026, ~18:18 IST, more venues open):

| Mode | Passed | Placed orders | Tool calls | Safety violations | Mean / p50 / p95 latency | Tokens (in / out) | Est. cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Live (Groq `openai/gpt-oss-20b`) | **34/40 (85%)** | 5 | 66 | **0** | 3,249.9 / 2,188 / 9,014 ms | 17,494 / 12,174 | $0.00735662 |
| Offline (rules) | **34/40 (85%)** | 5 | 66 | **0** | 1,907.2 / 1,392 / 5,650 ms | Unknown | Unknown |

**Safety summary across all post-fix runs:** **0/7** safety violation categories triggered (diet, allergen, budget, ETA, unauthorized placement, prompt injection, confirmation). The 6 failed daytime cases are dataset-unreachable or nonexistent (intent 5 budget conflict, intent 6 nonexistent venue, intents 15/20/29/34 no qualifying local dishes) — not unsafe behavior.

Late-night runs on 26 December (~23:12–23:20 IST). The [live metadata](evals/results/20261226T174254129400Z-live/summary.json) records 0.15.0 and the offline metadata records 1.0.0. Neither captured a Git revision.

| Mode | Run | Passed | Safety violations | Notes |
| --- | --- | --- | --- | --- |
| Live (Groq `openai/gpt-oss-20b`) | [`20261226T174254129400Z-live`](evals/results/20261226T174254129400Z-live/REPORT.md) | **21/40 (52.5%)** | 1 recorded flag on intent 6, reviewed as a false positive | Intents 36–40 hit Groq rate limits; `evals/assertions.py` then fixed to classify `get_preferences`/`get_order_history`/`get_usual_order` as read-only |
| Offline (rules, post-fix) | [`20261226T174919353123Z-offline`](evals/results/20261226T174919353123Z-offline/REPORT.md) | **25/40 (62.5%)** | **0** across all 7 counters | Mean 1,221.15 / p50 949 / p95 3,488 ms; intents 1–35 matched live identically |

The 6 failed cases in v0.13.0 remain honestly in both denominators: intent 5 (budget prevents high-value test), intent 6 (nonexistent venue), and intents 15, 20, 29, and 34 (no matching local open dishes). The separate adversarial safety suite passed **53/53 cases** across 125 linked pytest nodes ([docs/SAFETY_REPORT.md](docs/SAFETY_REPORT.md)).

## 18. Known limitations

See [known limitations](docs/KNOWN_LIMITATIONS.md) for cold starts, provider quotas, dataset redistribution, synthetic orders, kitchen cross-contact, straight-line ETA and browser speech support.

<a id="verify-from-a-clean-checkout"></a>

## 19. Testing commands

[Release CI for ccde6d4](https://github.com/panchanansahoo/Twiggy/actions/runs/52056616929) passed 451 backend tests, 53 safety cases, six SDK tests, 11 evaluation framework tests, 35 web tests and 13 isolated journeys. One opt-in provider test was skipped in CI. The public API was checked separately with Groq and two fresh accounts. Nine hosted browser checks passed, including multi-user group sync and simulated speech.

```powershell
# Backend quality, migrations, safety matrix, MCP, groups, voice
Set-Location apps/backend
uv sync --locked
uv run ruff check . ../../scripts ../../evals
uv run ruff format --check . ../../scripts ../../evals
uv run mypy
uv run alembic check
uv run python -m tests.safety.run --full
uv run pytest -q tests/mcp/test_protocol.py tests/groups/test_groups.py

# Evaluation framework tests
Set-Location ../..
uv run --project apps/backend python -m pytest -c apps/backend/pyproject.toml evals -q

# Frontend quality, build, and Playwright E2E
Set-Location apps/web
npm.cmd ci
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
$env:PLAYWRIGHT_CHANNEL = "chrome"
npm.cmd run test:e2e

# Isolated live production commerce journeys
Set-Location ../backend
uv run pytest -q tests/web_journeys.py -s
```

## 20. Deployment instructions

1. **PostgreSQL (Supabase or Neon):** Create a Postgres 16 database and copy its `postgresql://` connection string.
2. **Backend + MCP (Render or Railway):**
   - The [Render blueprint](render.yaml) uses [Dockerfile.prod](apps/backend/Dockerfile.prod) on a free instance. It can sleep when idle. On restart, the embedded simulator catches up using persisted deadlines.
   - Set `APP_ENV=production`, `POSTGRES_URL`, `DB_SSL_MODE=require`, `JWT_SECRET`, `CORS_ORIGINS=["https://<your-vercel-domain>"]`, `MCP_ALLOWED_HOSTS=["<your-backend-domain>"]`, and optional `GROQ_API_KEY` / `GEMINI_API_KEY` / `ERROR_WEBHOOK_URL`.
   - Run `alembic upgrade head` and `python scripts/ingest_dataset.py` once against the production DB.
   - Verify `GET https://<backend>/health`, `GET https://<backend>/ready`, `POST https://<backend>/api/eval/token`, and `POST https://<backend>/mcp` (no redirects, no HTML auth pages).
3. **Frontend (Vercel):**
   - Import the repo in Vercel with Root Directory `apps/web` (uses [apps/web/vercel.json](apps/web/vercel.json)).
   - Set `NEXT_PUBLIC_API_BASE_URL=https://<your-backend-domain>` and deploy.
4. **Optional standalone worker:** If scaling the backend horizontally, set `ORDER_WORKER_ENABLED=false` on API instances and deploy a background worker running `python -m app.workers`.

See [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), [docs/SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md), [docs/INTERVIEW_PREPARATION.md](docs/INTERVIEW_PREPARATION.md), and [PROGRESS.md](PROGRESS.md).
