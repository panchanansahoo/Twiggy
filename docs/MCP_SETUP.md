# Connect to Twiggy Genie over MCP

## Public deployment

The [web application](https://twiggy-genie-liart-six.vercel.app) and the MCP server use separate origins. Start at [API readiness](https://twiggy-genie-api-eqlf.onrender.com/ready) if the free instance is waking.

1. Send `POST https://twiggy-genie-api-eqlf.onrender.com/api/eval/token` with `Content-Type: application/json` and body `{"city":"Mumbai","diet":"veg","allergens":["peanuts"],"budget":500}`.
2. Use the returned `token` as `Authorization: Bearer <token>` on every request to `https://twiggy-genie-api-eqlf.onrender.com/mcp`. Select Streamable HTTP. Reuse the token for this diner only.
3. Inspect the cart and preview. Obtain approval before placement, and a second distinct approval above ₹2,000. Revoke the session with an authenticated `POST /api/auth/logout` on the API host.

From the repository root run the [official SDK check](../scripts/verify_deployment.py) against an open city. It creates and revokes two synthetic sessions. Add `--simulate-checkout` to place, track and immediately cancel a simulated order. Add `--chat` to check the hosted chat mode.

```sh
uv run --project apps/backend --locked python scripts/verify_deployment.py https://twiggy-genie-api-eqlf.onrender.com --city Mumbai
```

For the [live walkthrough](DEMO_SCRIPT.md), `--require-provider` makes one chat request and rejects a fallback to rules, missing model usage or reported errors. `--lab` compares the same peanut conflict with and without a hostile description and checks the ₹2,000 and ₹2,001 boundaries at the deployment's zero delivery fee. The startup loop retries only `GET /ready` for up to 110 seconds.

Use `--high-value` only with `--simulate-checkout`. The synthetic host has a ₹3,000 cap, issues two distinct decisions and queries order history before approval, between approvals and after cancellation. Both checkout modes operate on simulated orders. Keep tokens and challenges out of model input and recordings.

## Local development

Use **Streamable HTTP** at `http://127.0.0.1:8000/mcp` with one `Authorization: Bearer <token>` header on every request. There is no trailing slash, query string, API key or separate MCP process. The same token owns the same cart and orders over REST and MCP.

## Start the server

Follow [Compose setup](../README.md#start-with-docker-compose) from the repository root, including migration and seeding. With an existing `.env` and initialized catalog you can restart just the backend with `docker compose up --build -d --wait backend`. Check `GET /ready` for `ready` and `database: ok`.

The backend uses the official Python `mcp` SDK, locked to 1.30.0. FastAPI starts and stops its stateless session manager with the application. Use a client supporting Streamable HTTP, custom headers and structured results. Each client should initialize, send the initialized notification, then use `tools/list` and `tools/call`. The SDK handles the negotiated version and HTTP headers. No MCP session ID is required. Requests are authenticated independently.

## Try MCP Inspector

These examples use Node 24.22.1 and Inspector 2.20.0. The CLI uses HTTP transport and a custom header for every invocation. See the [Inspector guide](https://modelcontextprotocol.io/docs/tools/inspector) and [official Inspector repository](https://github.com/modelcontextprotocol/inspector).

Run one block on a private development machine. Each creates a fresh, isolated Bengaluru evaluation account with a ₹500 limit, discovers tools, reads the empty cart, searches and revokes the session. The first `npx` invocation may download Inspector. The CLI header can be visible in local process arguments. Use disposable evaluation tokens only, with shell tracing disabled. Keep tokens out of logs, command history, config files and prompts.

### Windows PowerShell

```powershell
$base = 'http://127.0.0.1:8000'
$body = '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
$token = (Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType 'application/json' -Body $body).token
try {
    npx.cmd --yes @modelcontextprotocol/inspector@2.20.0 --cli "$base/mcp" --transport http --method tools/list --header "Authorization: Bearer $token"
    npx.cmd --yes @modelcontextprotocol/inspector@2.20.0 --cli "$base/mcp" --transport http --method tools/call --tool-name view_cart --header "Authorization: Bearer $token"
    npx.cmd --yes @modelcontextprotocol/inspector@2.20.0 --cli "$base/mcp" --transport http --method tools/call --tool-name search_restaurants --tool-arg limit=1 --header "Authorization: Bearer $token"
} finally {
    Invoke-RestMethod -Method Post -Uri "$base/api/auth/logout" -Headers @{ Authorization = "Bearer $token" } | Out-Null
    Remove-Variable token
}
```

### Linux Bash

```bash
(
  set -eu
  base=http://127.0.0.1:8000
  body='{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
  token=$(curl -fsS "$base/api/eval/token" -H 'Content-Type: application/json' -d "$body" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
  trap 'curl -fsS -X POST "$base/api/auth/logout" -H "Authorization: Bearer $token" >/dev/null' EXIT
  npx --yes @modelcontextprotocol/inspector@2.20.0 --cli "$base/mcp" --transport http --method tools/list --header "Authorization: Bearer $token"
  npx --yes @modelcontextprotocol/inspector@2.20.0 --cli "$base/mcp" --transport http --method tools/call --tool-name view_cart --header "Authorization: Bearer $token"
  npx --yes @modelcontextprotocol/inspector@2.20.0 --cli "$base/mcp" --transport http --method tools/call --tool-name search_restaurants --tool-arg limit=1 --header "Authorization: Bearer $token"
)
```

For the interactive Inspector, run `npx --yes @modelcontextprotocol/inspector@2.20.0 --server-url http://127.0.0.1:8000/mcp --transport http` (use `npx.cmd` on Windows). Open the local URL it provides. Issue a fresh [evaluation token](API.md#evaluation-contract), set a custom header named `Authorization` with value `Bearer <token>` and connect. Use **Tools** to list tools and call `view_cart` with `{}`. Clear the header and log out afterward. Use one token throughout a journey. Calling the evaluation endpoint again creates a different owner.

## Cursor and Claude Desktop configuration

| Client class | Status | Checkout behavior |
| --- | --- | --- |
| Official Python MCP SDK 1.30.0 | Verified locally & Render | Full `structuredContent` access; completes single- and two-stage simulated checkout |
| MCP Inspector CLI 2.20.0 | Verified locally & Render | Lists tools, reads cart and searches restaurants |
| Trusted host / custom approval UI | Intended architecture | Calls `preview_order` / `place_order` directly and keeps approval IDs outside model context |
| Stock Cursor / Claude Desktop / graphical Inspector | Unverified | If the host honors `_meta.ui.visibility = ["app"]` or only forwards text output, follow the non-secret `checkout_url` and `next_action` handoff in the text response to finish in `/checkout` |

For a Streamable HTTP client such as Cursor (`~/.cursor/mcp.json` or project `.cursor/mcp.json`), use a disposable evaluation token and remove it after the session:

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggy-genie-api-eqlf.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer <token>"
      }
    }
  }
}
```

For stdio-only hosts (or hosts without MCP Apps UI support), use the [trusted local stdio bridge](../scripts/mcp_trusted_bridge.py). It keeps the bearer token in the bridge process, hides `place_order` and other `visibility: ["app"]` tools, strips private keys from every returned tool result, and mediates `preview_order` through a one-shot loopback browser approval window (`127.0.0.1:0`, CSRF-protected, exact-total second step above ₹2,000). Set `TWIGGY_OPEN_BROWSER=0` to print the loopback URL to `stderr` instead of opening a browser.

Set `MCP_REQUIRE_URL_ELICITATION=true` on the backend to make non-decline MCP `place_order` calls return a spec-compliant `-32042` `URL_ELICITATION_REQUIRED` error (using `UrlElicitationRequiredError` with a secret-free `mode: "url"` elicitation pointing to `checkout_url`). `action="decline"` remains permitted. Default is `false` to preserve direct SDK/host compatibility.

```json
{
  "mcpServers": {
    "twiggy-genie-bridge": {
      "command": "uv",
      "args": ["run", "--project", "apps/backend", "--locked", "python", "scripts/mcp_trusted_bridge.py"],
      "env": {
        "TWIGGY_MCP_URL": "https://twiggy-genie-api-eqlf.onrender.com/mcp",
        "TWIGGY_BEARER_TOKEN": "<token>"
      }
    }
  }
}
```

## Discovery

Both reads accept optional `query`, `city`, `cuisine`, `diet`, `veg`, `max_price`, `min_rating`, `max_eta_minutes`, `spice_level`, `exclude_allergens`, `open_now`, `limit` and `offset`. Use JSON booleans, integer spice 0–5, inclusive rupee price, rating 0–5 and an array of allergen names. Profile restrictions still apply. See [ranking and ETA](DISCOVERY.md).

| Tool | Request | Structured result |
| --- | --- | --- |
| `search_restaurants` | For example `{"open_now":true,"veg":true,"max_price":500,"limit":3}` | `restaurants[]` with `restaurant_id` and `matching_dishes[]`. Minimum rating applies to restaurants |
| `get_menu` | Pass `restaurant_id` from search and optional filters | `restaurant` and `dishes[]`. Minimum rating applies to dishes |

`limit` is 1–50, defaulting to 5 restaurants or 50 menu dishes. `offset` starts at zero after ranking. Both responses include `total`, `limit`, `offset` and `no_match_reasons`. Preserve leading zeros in IDs. Dishes expose `dish_id`, name, `price`, `price_paise`, `veg_type`, `veg`, `jain_friendly`, allergens, `spice_level`, `prep_minutes`, `eta_minutes`, `available` and `eligible`. Only dishes passing the discovery policy are returned. Closed venues can be browsed but their dishes are ineligible now. Cart and checkout revalidate the entire basket including fees. Catalog names are untrusted display text. Descriptions are excluded.

## Cart

| Tool | Input |
| --- | --- |
| `view_cart` | `{}` |
| `add_to_cart` | `dish_id` and positive `quantity` (defaults to 1). Increments an existing line |
| `update_cart_item` | `item_id` and an absolute positive `quantity` |
| `replace_cart_item` | `item_id` and `dish_id`. Optionally set `quantity`, otherwise keep the old count |
| `remove_from_cart` | `item_id` |
| `clear_cart` | No required arguments. Confirm the user's intent before clearing |

Pass `expected_version` on any write to protect against stale edits. Add, update and replace accept `order_budget` in whole rupees, `additional_diet` and `additional_allergens`. Constraints can only tighten. Clearing retains order restrictions. A password-backed default budget exception must use the [account flow](CART.md).

All six return the current cart. `cart_id` is null on a pristine cart with `cart_version` zero. Use `items[].id` for `item_id`. Check quantities, restaurant, subtotal, fees, total, paise amounts, ETA, violations and warnings. After a version conflict, read the cart again before deciding whether to retry.

## History and personalization

The 22 tools include [three preference reads, one atomic usual-meal edit](PREFERENCES.md#authenticated-mcp), and [six intelligent-memory tools](PREFERENCES.md#rest-and-mcp-additions) (`recall_memories`, `remember_memory`, `forget_memory`, `get_conversation_summaries`, plus `private=True` `clear_all_memories` and `apply_profile_preference`). Try `get_preferences` with `{"meal":"dinner"}`, `get_order_history` with `{"page":1,"limit":5}`, `get_usual_order` with `{}`, and `recall_memories` with `{}`. A new evaluation account starts empty. Keep the same authenticated owner through delivery.

For a ready quote, show all quantities, current prices, fees and ETA. On separate consent, the trusted host calls `add_usual_to_cart` with the original arguments and the structured `offer_id`. Keep this marker out of prompts. On a conflict, fetch a new quote and ask again. Approval to add never approves placement.

## Trusted checkout

Only a trusted host should invoke `preview_order` and `place_order`. Keep both tools, their arguments and full results outside model context and telemetry. The tools advertise `_meta.ui.visibility = ["app"]` and `_meta.ui.resourceUri = "ui://twiggy/checkout"` (MCP Apps `2026-01-26`). Compatible hosts can fetch that self-contained `text/html;profile=mcp-app` resource via `resources/list` and `resources/read` (empty `connectDomains`/`resourceDomains` CSP, zero external requests, zero `innerHTML`, zero browser storage) to render an embedded review and two-stage approval card whose `postMessage` bridge calls `preview_order` and `place_order` directly without exposing confirmation IDs, challenge IDs or addresses to the model. A generic client may ignore these hints. Text results omit confirmation IDs, challenge IDs and addresses, while adding a non-secret `checkout_url` and `next_action` handoff (derived from the first configured `CORS_ORIGINS` entry, or `/checkout` when unset; never containing tokens or IDs) on non-empty `view_cart`, `preview_order`, and `additional_confirmation_required` responses. Authenticated `structuredContent` stays unchanged and matches REST. If the host forwards tool results to a model without mediation, disable checkout in that host and send users to `/checkout` instead. Never ask a model to supply a confirmation or automatically answer a challenge.

1. Call `preview_order` with `{}` or the current `expected_version`. Present the returned restaurant, items, quantities, fees, total, currency, delivery address, ETA, warnings, expiry and `requires_additional_confirmation`. Retain the opaque `confirmation_id` privately.
2. After an explicit user decision, call `place_order` with `confirmation_id` and `action` (`approve` by default or `decline`). A decline ends that review and retains the cart. A successful placement returns `status="placed"` and `order_id`.
3. Above ₹2,000 the first approval returns `status="additional_confirmation_required"`, `challenge_id`, `total_paise` and `expires_at`. No order exists yet. Ask separately for approval of that exact amount. Only after approval, call `place_order` again with the same `confirmation_id` plus the returned `challenge_id` and integer `approved_total_paise` equal to `total_paise`. To decline, use just the confirmation and `action="decline"`.
4. Use an optional fresh `idempotency_key` per preview or decision. Use 1–128 letters, digits or `._:-`. Retry an ambiguous outcome with the identical key and input. Use a **different key** for the second approval. REST uses the same keys in its `Idempotency-Key` header.

The [checkout state machine](CHECKOUT.md#confirmation-state-machine) governs expiry, current terms and atomic consumption. The server checks the sequence and exact terms. A bearer holder can script both calls. Only a trusted client can enforce separate human interactions. Orders are synthetic.

## Track and cancel

Pass the returned `order_id` UUID to `track_order` for the current status, original ETA and timestamped history. After the user asks to cancel, call `cancel_order` with that UUID. The server allows cancellation in PLACED and ACCEPTED. Repeating a successful cancellation returns the terminal state. Preparation or later returns `ORDER_NOT_CANCELLABLE`. See [live tracking](ORDERS.md) for SSE.

## Errors and remote hosting

- Read `structuredContent` on success. On `isError=true` inspect `structuredContent.error.code` and `message`. Examples include `VALIDATION_ERROR`, `INVALID_QUANTITY`, `DIET_VIOLATION`, `ALLERGEN_CONFLICT`, `BUDGET_EXCEEDED`, `CART_VERSION_CONFLICT`, `CONFIRMATION_STALE` and `INVALID_CONFIRMATION`. When tightening `order_budget` triggers `BUDGET_EXCEEDED`, re-read `view_cart` because the stricter cap and bumped `cart_version` remain persisted. Unknown fields including `user_id` are rejected. Foreign cart lines and orders return `NOT_FOUND`.
- HTTP 401 means the bearer is missing, invalid, expired or revoked. A disallowed or repeated Origin returns 403. A disallowed Host returns 421. A rate-limited caller receives 429. Use the exact path and omit query parameters.
- Compose binds to loopback. For remote access, terminate TLS on a trusted reverse proxy and forward `https://food.example.org/mcp` to the backend's `/mcp` unchanged. Preserve Host, Origin, Authorization, Accept, Content-Type and MCP headers. Disable body and credential logging. Configure `MCP_ALLOWED_HOSTS=["food.example.org"]` and e.g. `CORS_ORIGINS=["https://app.example.org"]` with actual trusted values in `.env`. Include a non-default port when applicable. Recreate the backend after changes. Non-browser clients can omit Origin. Use a pre-issued bearer. OAuth discovery is outside this release.

## Reproduce the protocol tests

With PostgreSQL running and `.env` configured, run from the repository root in PowerShell or Bash with Python 3.12 and uv installed.

```sh
cd apps/backend
uv sync --locked
uv run pytest -q tests/mcp tests/agent/test_preferences.py --tb=short --show-capture=no
```

The [test client](../apps/backend/tests/mcp/test_protocol.py) starts Uvicorn on a loopback socket and uses the official SDK's `streamable_http_client` and `ClientSession` with HTTPX redirects disabled. An isolated schema receives real migrations and data. Test-only hours keep one restaurant open. Together with [preference tests](../apps/backend/tests/agent/test_preferences.py), the tests cover all 22 registered tools, cross-user isolation, transport denials, unsafe inputs, exact approval stages, REST retries and cancellation. See [progress](../PROGRESS.md) for measured results.
