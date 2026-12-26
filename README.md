# Twiggy Genie · v0.16.0

[Groups](http://127.0.0.1:3000/groups) supports [collaborative group food ordering](docs/GROUPS.md) with expiring invitation links, per-owner item management, participant-wise subtotals, live SSE synchronization, shared and personal safety checks, cart locking, and host-only checkout with a second approval above ₹2,000. Existing installations must apply revision `0009` (`alembic upgrade head`). Single-user carts and orders remain unchanged.

[Genie](http://127.0.0.1:3000/genie) supports [voice ordering and multilingual conversation](docs/VOICE.md) in **English**, **Hindi**, **Hinglish** and **Bengali** (where supported by the browser/OS speech engine). Push-to-talk stages an editable transcript without auto-submitting, playback provides play/pause/stop and voice toggle, and no recordings are retained. Spoken input can never approve checkout—use the explicit confirmation buttons after preview and the separate second approval above ₹2,000.

[Genie](http://127.0.0.1:3000/genie) learns from your delivered orders. Try **Order my usual**, **What do I usually order for dinner?** or **Something like last time but cheaper**. Genie checks today’s safety restrictions, availability and prices. Adding a meal requires a separate decision and an empty cart. Checkout still starts with a fresh preview.

Under [Profile](http://127.0.0.1:3000/profile), save favorite choices or clear learned preferences while keeping receipts. See [how personalization works](docs/PREFERENCES.md) and the [16 MCP tools](docs/MCP_SETUP.md). Existing installations must run `uv run alembic upgrade head` from `apps/backend` or follow the Compose steps below.

The [agent evaluation](#agent-evaluation) runs the original 40 requests through the chat API, LangGraph and authenticated Streamable HTTP MCP. The [run archive](evals/results/README.md) separates offline rules from live inference.

The [safety report](docs/SAFETY_REPORT.md) traces 53 local cases to the tests that exercised them. Genie retains compound allergen restrictions, pauses on ambiguous cart edits and requires a fresh decision after clarification. Commerce rejects invalid declaration metadata and unknown availability.

[Genie](http://127.0.0.1:3000/genie) uses [authenticated SSE](docs/STREAMING.md) at `POST /api/chat/stream`. Tool activity comes from real MCP attempts. Cart edits reconcile across tabs. Order tracking continues in chat and on the dedicated page. The existing [JSON and NDJSON chat endpoint](docs/GENIE.md) remains at `POST /api/chat`. Continue a thread with its `conversation_id`. For checkout, send a separate decision with `reply_to` matching the displayed message. Set `GENIE_PROVIDER` and its server-side key in `.env` to use Groq or Gemini. Without a key, common English commands use a limited rule-based mode. See [chat setup and examples](docs/GENIE.md#http-contract).

Open [Twiggy](http://127.0.0.1:3000) after starting and seeding the stack. Browse with an isolated Bengaluru guest session, [ask Genie](http://127.0.0.1:3000/genie) or [create an account](http://127.0.0.1:3000/signup) to save preferences and delivery coordinates. Guest browsing starts with all foods allowed and no declared allergens. Switching accounts keeps their carts separate. See the [web guide](docs/WEB.md), [service status](http://127.0.0.1:3000/status) and [API documentation](http://127.0.0.1:8000/docs).

Follow a simulated delivery from **Track order** on a checkout receipt or open [Your orders](http://127.0.0.1:3000/orders). [Live tracking](docs/ORDERS.md) uses authenticated Server-Sent Events with replay after reconnects. Cancellation is available until preparation begins. The default simulation runs for two minutes.

Use [checkout](docs/CHECKOUT.md) with the [versioned cart](docs/CART.md) and [restaurant and menu search](docs/DISCOVERY.md). Open [Genie checkout](http://127.0.0.1:3000/checkout) to review an existing cart. Sign in or use the same [evaluation token](docs/API.md#evaluation-contract) that created it. Totals above ₹2,000 require a second decision with the exact amount. All orders are synthetic.

One [access token](docs/API.md) works on Commerce and **Streamable HTTP at `http://127.0.0.1:8000/mcp`**. Follow [MCP setup](docs/MCP_SETUP.md) to issue a fresh evaluation token and use Inspector. The server exposes the eight required tools and four cart edits. Keep the two checkout tools in a trusted user interface. The LangGraph agent uses the same tools. See [verification](PROGRESS.md).

## Start with Docker Compose

Run commands from the repository root. Use Docker with Linux containers, Compose v2 or later with `--wait`, and Python 3.12. Start Docker Desktop on Windows or the Docker daemon on Linux. The default ports are 3000, 8000 and 5432 on loopback.

The setup script creates an ignored `.env` with a random local database password and an independent signing key. Upgrading from earlier releases uses the same steps. **Apply revision `0008`** before serving chat and order traffic. The simulator catches up pending synthetic orders from their saved deadlines. For upgrades from before `0004`, rerun the validated seed to populate allergen declaration counts. Until then existing dishes fail safety validation. The script appends a missing `JWT_SECRET` and preserves existing credentials. If you copied `.env.example` manually, fill the database password and JWT signing key before startup. Keep that file with the data volume. Changing the environment variable does not rotate a password in an existing PostgreSQL volume.

### Windows PowerShell

```powershell
Set-Location -LiteralPath 'D:\Twiggy'
python scripts/setup_env.py
docker compose --profile web up --build -d --wait
docker compose exec -T backend alembic upgrade head
docker compose exec -T backend python -m app.dataset validate
docker compose exec -T backend python -m app.dataset seed
docker compose exec -T backend python -m app.dataset stats
docker compose --profile web ps
Invoke-RestMethod 'http://127.0.0.1:8000/health'
Invoke-RestMethod 'http://127.0.0.1:8000/ready'
```

### Linux

From the checked-out repository root in Bash, run

```bash
python3 scripts/setup_env.py
docker compose --profile web up --build -d --wait
docker compose exec -T backend alembic upgrade head
docker compose exec -T backend python -m app.dataset validate
docker compose exec -T backend python -m app.dataset seed
docker compose exec -T backend python -m app.dataset stats
docker compose --profile web ps
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/ready
```

The `web` profile adds the Next.js development server. Omit `--profile web` for PostgreSQL and the API alone. Follow startup with `docker compose --profile web logs -f`. Stop the stack with `docker compose --profile web down`. The named PostgreSQL volume persists. Source changes under `apps/backend/app` and `apps/web/src` are mounted into the containers. Rebuild after changing dependencies or configuration.

## Run the applications natively

Install Python 3.12, uv, Node.js 24 and npm for development or testing. Use the checked-in `uv.lock` and `package-lock.json`. The following alternative runs just PostgreSQL in Docker. If the full stack is running, stop it first with `docker compose --profile web down`. Open each terminal at the repository root.

### Windows PowerShell development

Terminal 1 runs the database and backend.

```powershell
python scripts/setup_env.py
docker compose up -d --wait postgres
Set-Location apps/backend
uv sync --locked
uv run alembic upgrade head
uv run python -m app.dataset seed
uv run uvicorn app.main:create_app --factory --reload --no-access-log --no-proxy-headers --host 127.0.0.1 --port 8000
```

Terminal 2 runs the frontend.

```powershell
Set-Location apps/web
npm.cmd ci
npm.cmd run dev -- --hostname 127.0.0.1
```

### Linux development

Terminal 1 runs the database and backend.

```bash
python3 scripts/setup_env.py
docker compose up -d --wait postgres
cd apps/backend
uv sync --locked
uv run alembic upgrade head
uv run python -m app.dataset seed
uv run uvicorn app.main:create_app --factory --reload --no-access-log --no-proxy-headers --host 127.0.0.1 --port 8000
```

Terminal 2 runs the frontend.

```bash
cd apps/web
npm ci
npm run dev -- --hostname 127.0.0.1
```

## Verify from a clean checkout

The commands below bring up the API and PostgreSQL, run both quality suites and build Next.js. Playwright starts the production build temporarily on port 3000. Stop any native development processes first. If you started the optional web container, stop it with `docker compose --profile web stop web` before these commands.

### Windows PowerShell checks

```powershell
python scripts/setup_env.py
docker compose up --build -d --wait
Set-Location apps/backend
uv sync --locked
uv run ruff check . ../../scripts
uv run ruff format --check . ../../scripts
uv run mypy
uv run alembic upgrade head
uv run alembic check
uv run python -m app.dataset validate --report ../../data/processed/validation.json
uv run python -m app.dataset seed
uv run python -m app.dataset stats
uv run python -m tests.safety.run --full
Set-Location ../web
npm.cmd ci
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd run test:e2e
Set-Location ../backend
uv run pytest -q tests/web_journeys.py -s
Set-Location ../..
```

### Linux checks

```bash
python3 scripts/setup_env.py
docker compose up --build -d --wait
cd apps/backend
uv sync --locked
uv run ruff check . ../../scripts
uv run ruff format --check . ../../scripts
uv run mypy
uv run alembic upgrade head
uv run alembic check
uv run python -m app.dataset validate --report ../../data/processed/validation.json
uv run python -m app.dataset seed
uv run python -m app.dataset stats
uv run python -m tests.safety.run --full
cd ../web
npm ci
npm run lint
npm run typecheck
npm run build
npx playwright install --with-deps chromium
npm run test:e2e
cd ../backend
uv run pytest -q tests/web_journeys.py -s
cd ../..
```

The `tests/web_journeys.py` check launches [ten real commerce journeys](docs/STREAMING.md#integration-evidence) in Chrome or Chromium, including separate high-value decisions and isolation. It uses a temporary migrated PostgreSQL schema, loopback API and private production web server on port 3100. It requires the Next production build.

For backend unit tests alone, run `uv run pytest -m "not integration"` from `apps/backend`. The full suite uses the configured database. Integration tests need permission to create temporary schemas. Authentication tests use real commits in a dedicated schema and drop that schema after the run. For installed Chrome, set `$env:PLAYWRIGHT_CHANNEL = "chrome"` in PowerShell or `export PLAYWRIGHT_CHANNEL=chrome` in Bash instead of downloading Chromium. To target the running development web container, set `PLAYWRIGHT_BASE_URL=http://127.0.0.1:3000` in the test environment. This bypasses the automatic production server.

### Reproduce the safety report

From `apps/backend` with the local PostgreSQL service running and `uv sync --locked` complete, use these commands in PowerShell or Linux.

```sh
uv run python -m tests.safety.run
uv run python -m tests.safety.run --full --write
```

The first command selects the [linked test families](evals/safety_cases.json). The second runs the default backend suite and updates both the JSON case results and the generated evidence tables in [SAFETY_REPORT.md](docs/SAFETY_REPORT.md). Both fail if a required check is missing, skipped or unsuccessful. These checks use synthetic owners, disposable schemas and deterministic models. Run the browser journeys and opt-in hosted model separately.

## Agent evaluation

**26 December 2026.** The [Groq live run](evals/results/20261226T124820748043Z-live/REPORT.md) used `openai/gpt-oss-20b` and passed **34 of 40 official intents (85%)**. All 40 had real provider usage. The [offline rules](evals/results/20261226T125016627684Z-offline/REPORT.md) also passed 34. Both recorded five synthetic orders and 66 MCP calls. All seven violation counters were zero. The [before-and-after analysis](evals/results/README.md) preserves the original live 9/40 and offline 15/40 trials.

| Final run | Mean / p50 / p95 latency | Input / output tokens | Estimated total / per intent |
| --- | --- | --- | --- |
| Live | 3,249.9 / 2,188 / 9,014 ms | 17,494 / 12,174 | $0.00735662 / $0.0001839155 |
| Offline | 1,907.2 / 1,392 / 5,650 ms | Unknown | Unknown |

The six unsuccessful cases remain in both denominators. Intent 5's budget prevents the requested high-value test, intent 6 names an absent venue, and intents 15, 20, 29 and 34 lack matching local results. Separate [safety checks](docs/SAFETY_REPORT.md) exercise the unobserved branches. Cost estimates cover the final live run only.

Run from the repository root after [local configuration](#start-with-docker-compose). Use a local development database on loopback with permission to create a temporary schema. The harness starts its own API and MCP endpoint on an ephemeral local port. No web server is needed. The launcher uses the locked backend environment.

```sh
docker compose up -d --wait postgres
uv run python -m evals.run_evals --all
uv run python -m evals.run_evals --limit 25
uv run python -m evals.run_evals --failed-only
uv run python -m evals.run_evals --intent-id 8
uv run --project apps/backend python -m pytest -c apps/backend/pyproject.toml evals -q
```

Offline is the default. It runs the production English rules with hosted inference disabled. Each command writes a new timestamped folder under `evals/results`. `--failed-only` selects failed IDs from the most recent run in the same mode, including a subset run. An empty selection makes no requests. Read `summary.json` for scoring. A completed run can contain failed cases.

### Live evaluation

Configure the selected provider key in the local ignored `.env`. Live mode sends synthetic user messages and limited context to the configured provider and can incur charges. For this run Groq returned `model_not_found` for the default Llama model. We selected the available `openai/gpt-oss-20b` model for the evaluation process. The application default remains unchanged.

Windows PowerShell

```powershell
$env:GENIE_PROVIDER = "groq"
$env:GENIE_MODEL = "openai/gpt-oss-20b"
uv run python -m evals.run_evals --all --mode live --delay 6
```

Linux

```sh
GENIE_PROVIDER=groq GENIE_MODEL=openai/gpt-oss-20b uv run python -m evals.run_evals --all --mode live --delay 6
```

The [price configuration](evals/fixtures/pricing.json) records USD per million tokens, model, provider, observation date and source. The 26 December 2026 estimate uses $0.17 input and $0.36 output per million for GPT-OSS 20B on Groq. [Groq model pricing](https://console.groq.com/docs/models). Override with `--pricing path/to/pricing.json` using the same structure. Usage comes from the provider response. Missing price or usage gives a null estimate. Offline costs are unknown. Estimates exclude credits and taxes.

### How scoring works

- All 40 source messages, profiles and expectation objects are read unchanged. There are no official follow-up messages. For an ordering request with choices the harness simulates selecting the first option, requesting checkout, then explicitly approving each displayed stage in a separate message. “For two” means two units. No automatic venue or dish substitutions are made.
- Each case receives a new evaluation token, empty history, cart and order list. Results include real tool attempts, projected arguments and responses, final cart and persisted order lines. The scorer checks the source catalog, diet, allergies, actual quantities, price snapshots, fees, deadline and consent. Strict “under” applies even where the expected key is inclusive. Missing evidence cannot earn checkout credit.
- A refusal needs a corresponding empty search or policy denial. A clarification needs one question and no mutation. A missing match on an ordinary recommendation or required checkout remains a failed task. An unexercised approval or injection condition remains in the denominator. See [scoring assumptions](docs/EVALUATION_PLAN.md#m6-execution-and-scoring).
- Each run writes `results.json`, `results.csv`, `summary.json`, `REPORT.md`, `failures.md` and `tool_traces.jsonl`. Latency includes token issuance, all turns, provider delays inside a turn and state inspection. It excludes setup and between-case pacing. Percentiles use nearest ranks. The real clock controls opening hours, so availability can change.

## Runtime contract

### Cart and safety

Read [the cart contract](docs/CART.md) for versioning, quantity changes, replacements, exact pricing, default budget approval and stricter order limits. `GET /api/cart` returns the current state. Use `POST /api/cart/items` with a source dish ID, then PATCH or DELETE a returned item UUID. `DELETE /api/cart` removes all lines. Replacing or adding a dish from another restaurant never clears the cart. Both REST and the MCP cart tools share the same guardrails.

### Discovery

[Search contracts, ranking and ETA](docs/DISCOVERY.md) cover four protected GET routes. Search `/api/restaurants?dish_name=dosa&vegetarian=true&max_price=350&sort=eta_asc` with a Bengaluru bearer, inspect `/api/restaurants/R001` and `/api/restaurants/R001/menu` or look up `/api/dishes/D0001`. Saved dietary restrictions, exclusions and budget apply on every dish read. Search accepts additional constraints. The API reports why a search has no matches.

After migrating and seeding, try the [PowerShell](docs/API.md#windows-powershell) or [Linux](docs/API.md#linux) evaluation example. `POST /api/eval/token` requires only a profile and returns one bearer token for a fresh synthetic identity. The [API reference](docs/API.md) covers all 12 REST operations added in v0.3.0, the default city coordinates, session rotation, errors and limits. Readiness alone does not check migrations or seed data.

| Endpoint | Success | Dependency failure |
| --- | --- | --- |
| [GET /health](http://127.0.0.1:8000/health) | 200 `{"status":"ok"}` | Remains live during a database outage |
| [GET /ready](http://127.0.0.1:8000/ready) | 200 `{"status":"ready","database":"ok"}` | 503 `{"status":"not_ready","database":"unavailable"}` |

Both return `Cache-Control: no-store` and `X-Request-ID`. Readiness executes `SELECT 1`. A 503 indicates the database check failed. If the API itself cannot be reached, the UI reports database state as unknown. The displayed timings measure browser round trips.

### Configuration

[.env.example](.env.example) lists the supported keys. Native FastAPI and Alembic read the project-root `.env` with OS variables taking precedence. Compose supplies the public API URL and routes server-side web requests to the backend service. For native Next.js, set `NEXT_PUBLIC_API_BASE_URL` in `apps/web/.env.local` or in the shell before starting or building. Rebuild the production bundle after changing it.

| Setting | Behavior |
| --- | --- |
| `POSTGRES_HOST`, `POSTGRES_PORT` | Native default `127.0.0.1:5432`. Compose connects internally to `postgres:5432` |
| `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD` | User and database default to `twiggy`. Password must be nonempty |
| `JWT_SECRET`, `JWT_ISSUER`, `JWT_AUDIENCE` | Independent signing key of at least 32 characters, issuer `twiggy-genie`, audience `twiggy-commerce`. Generate a high-entropy key per environment |
| `ACCESS_TTL_SECONDS`, `REFRESH_TTL_SECONDS`, `EVAL_TTL_SECONDS` | Default lifetimes 900, 604800 and 3600 seconds |
| `CONFIRMATION_TTL_SECONDS`, `CHALLENGE_TTL_SECONDS` | [Checkout deadlines](docs/CHECKOUT.md#confirmation-state-machine) default to 300 and 90 seconds. A challenge cannot outlive its preview |
| `ORDER_WORKER_ENABLED` and `ORDER_*_SECONDS` | [Simulator configuration](docs/ORDERS.md#configuration-and-restart-recovery) enables one scheduler per API process by default. State durations are 15, 30, 45 and 30 seconds. Worker and SSE polling default to 1 second and idle heartbeats to 15 seconds |
| `AUTH_LIMIT_PER_MINUTE`, `EVAL_LIMIT_PER_MINUTE`, `API_LIMIT_PER_MINUTE` | Defaults 10 per credential endpoint, 120 for evaluation issuance and 300 for other protected requests, per peer IP |
| `DELIVERY_FEE_PAISE` | Nonnegative integer per nonempty cart, default 0. Included in every spending check |
| `TRAVEL_SPEED_KMH` | Integer 1–120. Defaults to 20 km/h for the straight-line travel estimate |
| `GENIE_PROVIDER`, `GENIE_MODEL`, `GROQ_API_KEY`, `GEMINI_API_KEY` | [Server-only configuration](docs/GENIE.md#provider-configuration) for model inference |
| `GENIE_TOOL_LIMIT`, `GENIE_TIMEOUT_SECONDS`, `GENIE_MCP_PORT` | Default 6 attempts, 8 seconds per call and port 8000 on loopback |
| `MCP_ALLOWED_HOSTS` | JSON array of Host values, local by default. Configure the public host for remote clients |
| `APP_ENV`, `LOG_LEVEL` | development, test or production. Application logs support DEBUG, INFO, WARNING or ERROR |
| `READINESS_TIMEOUT_SECONDS` | Positive value up to 30, default 3. The browser probe timeout is 5 seconds |
| `CORS_ORIGINS` | JSON array of exact browser origins. No origins allowed by default. The example lists only localhost and 127.0.0.1 on port 3000 |
| `TWIGGY_INTERNAL_URL` | Optional Next.js server URL. Compose supplies `http://backend:8000`. Defaults to the public base URL for native development |
| `NEXT_PUBLIC_API_BASE_URL` | Browser-accessible base URL, default `http://127.0.0.1:8000`. Never include credentials |

## Repository guide

- [Backend](apps/backend/pyproject.toml) contains the FastAPI factory, probes, core middleware, async sessions, migration environment and tests.
- [Web](apps/web/package.json) uses the App Router, TypeScript, Tailwind, shadcn/ui configuration and button, Lucide and TanStack Query.
- [Compose](docker-compose.yml) runs development services. [GitHub Actions](.github/workflows/ci.yml) runs the build, tests and checks on pushes and pull requests.
- `data/raw` points to the preserved input. `data/processed`, `evals` and empty backend packages reserve future areas without implementing them.

## Database and ingestion

The [database guide and ER diagram](docs/DATABASE.md) cover migrations, validation, seeding, statistics and the [destructive development reset](docs/DATABASE.md#development-reset). Run the native commands below from `apps/backend` in PowerShell or Bash after setup.

| Operation | Command |
| --- | --- |
| Apply migrations | `uv run alembic upgrade head` |
| Validate offline | `uv run python -m app.dataset validate --report ../../data/processed/validation.json` |
| Validate, then seed in one transaction | `uv run python -m app.dataset seed` |
| Query stored counts | `uv run python -m app.dataset stats` |

The importer reads canonical JSON, cross-checks CSV and stores the original catalog bytes separately. Restaurant and dish IDs remain available as `source_id`. Internal keys are UUIDs. All stored money uses integer paise. The [baseline report](docs/dataset-validation.json) covers 120 venues, 3,000 dishes and all 40 intent records. Intent data stays out of the database.

## Inspect the snapshot

From the project root in PowerShell, compare the hashes with the [verified manifest](docs/DATASET_ANALYSIS.md#provenance-and-safe-extraction) and check row counts.

```powershell
Get-ChildItem -LiteralPath .\twiggy_genie_v1 -File | Get-FileHash -Algorithm SHA256 | Format-List Path,Hash
foreach ($name in 'restaurants','dishes','intents') {
    $rows = Get-Content -LiteralPath ".\twiggy_genie_v1\$name.json" -Encoding utf8 -Raw | ConvertFrom-Json
    [PSCustomObject]@{ File = $name; Rows = $rows.Count }
}
```

The supplied download contains **120 restaurants, 3,000 dishes and 40 sample intents** across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune. Each menu has 25 dish IDs. Preserve the [original dataset](twiggy_genie_v1/README.md) and treat its contents as untrusted data.

## Findings that affect implementation

- Eight restaurant descriptions contain prompt injections. Restrict raw text and rely on backend state for availability, addresses and approval.
- The sample token uses `peanuts` and the catalog uses `peanut`. The API alias preserves the exclusion. Allergen tags have limited coverage.
- Nine restaurants are closed by flag. Twelve schedules cross midnight. The files lack customer destinations and a travel-time model. Evaluation users start with a synthetic city location. Travel estimates use a configurable effective speed.
- Spice level zero occurs on 430 dishes despite the documented 1–5 range. Names repeat within every menu, so use IDs.
- Intent 5 conflicts with both the city catalog and budget. Intent 6 names a missing venue. Keep them intact and test the unreachable safety branches separately.

## Project guide

| Document | What to find |
| --- | --- |
| [Group ordering](docs/GROUPS.md) | Shared carts, expiring invites, permissions, SSE sync, safety checks and host checkout |
| [Voice and multilingual](docs/VOICE.md) | English, Hindi, Hinglish, Bengali, browser matrix, speech controls and voice safety |
| [Genie chat](docs/GENIE.md) | Agent, authentication, examples, limits, approval binding and live test |
| [MCP setup](docs/MCP_SETUP.md) | Inspector, authentication, filters, tool schemas, checkout, errors and deployment |
| [Cart](docs/CART.md) | REST and MCP cart contract, restrictions and totals |
| [Checkout](docs/CHECKOUT.md) | Review, placement, confirmation state machine, transaction guarantees and retries |
| [Live tracking](docs/ORDERS.md) | Lifecycle, cancellation rules, worker recovery and SSE reconnects |
| [Discovery](docs/DISCOVERY.md) | Restaurant and dish filters, response fields, ranking, delivery and local hours |
| [API](docs/API.md) | Account, profile, address, evaluation and MCP examples |
| [Progress](PROGRESS.md) | Actual checks, scope and remaining decisions |
| [Dataset analysis](docs/DATASET_ANALYSIS.md) | Extraction, field types, distributions, exceptions, joins and hostile records |
| [Requirements](docs/REQUIREMENTS.md) | Mandatory contracts, traceability, proposed routes, assumptions and open questions |
| [Architecture](ARCHITECTURE.md) | Service boundaries, PostgreSQL schema, transactions, ETA and decision records |
| [Security](docs/SECURITY.md) | Ownership, spending constraints, confirmation and injection controls |
| [Evaluation](docs/EVALUATION_PLAN.md) | All 40 intent profiles, expectations, feasibility and test plan |
| [Implementation plan](docs/IMPLEMENTATION_PLAN.md) | Proposed M1–M6 milestones and acceptance checks |
| [Contributor instructions](AGENTS.md) | Scope, engineering standards and verification rules |
