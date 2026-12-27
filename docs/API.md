# Twiggy Genie API · v0.14.0

[Meal preferences](PREFERENCES.md#control-and-privacy) use authenticated `GET /api/preferences`, `PATCH /api/preferences` and `DELETE /api/preferences/inferred` (which also clears inferred soft memory notes). [Intelligent memory](PREFERENCES.md#rest-and-mcp-additions) adds `GET/POST /api/memories`, `PATCH/DELETE /api/memories/{id}`, `DELETE /api/memories?confirm=true`, `GET /api/conversations/summaries` and `DELETE /api/conversations/{id}/summary`. Changes affect the caller only.

The [web interface](WEB.md) uses a same-origin proxy on port 3000. Public clients continue to call FastAPI on port 8000 directly. [Chat](GENIE.md#http-contract) supports JSON and opt-in NDJSON. Use [authenticated SSE](STREAMING.md) at `POST /api/chat/stream` for live activity and committed replies.

The [chat API](GENIE.md#http-contract) adds authenticated `POST /api/chat`, `GET /api/conversations` and `GET /api/conversations/{id}`. Supply the assistant prompt's public `message_id` in `reply_to` on each approval. The agent never accepts a checkout capability from the client.

Run the [setup, migration and seed steps](../README.md#start-with-docker-compose) first. The local base URL is `http://127.0.0.1:8000`. See [OpenAPI](http://127.0.0.1:8000/docs) for REST schemas. The MCP protocol uses its own transport. Send JSON and use HTTPS for remote access. Keep tokens out of URLs, prompts, logs and shell history.

## Orders and tracking

The [order API](ORDERS.md#authenticated-http-contract) exposes `GET /api/orders`, `GET /api/orders/{order_id}`, `GET /api/orders/{order_id}/track`, `POST /api/orders/{order_id}/cancel` and `GET /api/orders/{order_id}/events`. Every operation requires the original authenticated owner. [Reconnect the SSE stream](ORDERS.md#resuming-an-event-stream) using the last processed sequence number. The order status field uses the uppercase lifecycle names. The placement receipt keeps its v0.6.0 format.

## Authenticated checkout

The [checkout contract](CHECKOUT.md) covers `POST /api/orders/preview` and `POST /api/orders/place`. Use one authenticated bearer and a fresh `Idempotency-Key` per operation. Reuse that key only for the same request. The preview uses the current default address. The first placement above ₹2,000 returns a challenge and leaves the cart intact. The [Genie review page](http://127.0.0.1:3000/checkout) collects a separate exact-total approval.

## Authenticated cart

The [cart API](CART.md) documents GET and DELETE `/api/cart`, POST `/api/cart/items`, PATCH and DELETE `/api/cart/items/{item_id}`, spending limits, fees, version conflicts and MCP parity. Supply one authenticated bearer. All five operations return the current cart on success.

## Authenticated discovery

See the [catalog API](DISCOVERY.md) for query fields, exact prices, delivery durations, no-match codes, sorting and pagination. All four GET routes accept the access tokens below.

| Path | Response |
| --- | --- |
| `/api/restaurants` | Restaurant page with matching dishes |
| `/api/restaurants/{restaurant_id}` | Venue details and availability |
| `/api/restaurants/{restaurant_id}/menu` | Restaurant and filtered dish page |
| `/api/dishes/{dish_id}` | Compatible dish with delivery estimate |

## Evaluation contract

`POST /api/eval/token` is public. It requires no signup, API key, prior session or additional parameter. Send

```json
{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}
```

The only response field on HTTP 200 is

```json
{"token":"..."}
```

Every successful call creates a new user, profile, default address and session, even for identical simultaneous bodies. A token is valid for one hour by default. Use it directly in `Authorization: Bearer <token>` at `/mcp` and protected Commerce routes such as `GET /api/profile`. There is no evaluation refresh token. Logout revokes access. Requesting another token starts a different user.

### Windows PowerShell

```powershell
$base = 'http://127.0.0.1:8000'
$body = '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
$issued = Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType 'application/json' -Body $body
$headers = @{ Authorization = "Bearer $($issued.token)" }
Invoke-RestMethod -Uri "$base/api/profile" -Headers $headers
$search = Invoke-RestMethod -Uri "$base/api/restaurants?dish_name=dosai&max_price=350&page_size=3" -Headers $headers
$search.restaurants | Select-Object id, name, is_open, travel_minutes
$headers.Accept = 'application/json, text/event-stream'
$init = '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"local-check","version":"1"}}}'
Invoke-RestMethod -Method Post -Uri "$base/mcp" -ContentType 'application/json' -Headers $headers -Body $init
Invoke-RestMethod -Method Post -Uri "$base/api/auth/logout" -Headers $headers
Remove-Variable issued, headers
```

### Linux

```bash
python3 - <<'PY'
from json import dumps, load
from urllib.request import Request, urlopen

def call(path, body=None, token=None):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = dumps(body).encode() if body is not None else None
    with urlopen(Request("http://127.0.0.1:8000" + path, data, headers), timeout=10) as response:
        return load(response) if response.status != 204 else None

token = call("/api/eval/token", {"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500})["token"]
print(call("/api/profile", token=token))
search = call("/api/restaurants?dish_name=dosai&max_price=350&page_size=3", token=token)
print([(r["id"], r["name"], r["is_open"], r["travel_minutes"]) for r in search["restaurants"]])
print(call("/mcp", {"jsonrpc":"2.0","id":1,"method":"initialize","params":{
    "protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"local-check","version":"1"}}}, token))
call("/api/auth/logout", {}, token)
PY
```

The examples initialize once and sign out. For a complete session see [Inspector and the 12 tool contracts](MCP_SETUP.md) and [official SDK tests](../apps/backend/tests/mcp/test_protocol.py). Authenticate every request at exactly `/mcp`. Catalog, cart, checkout, tracking and cancellation share Commerce services. All orders remain synthetic.

### Supported profiles and default locations

- Diet is one of `veg`, `jain`, `eggetarian` or `nonveg`. Supply an array of up to 32 allergen strings. Supported codes are `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy` and `tree_nut`. Case, spaces and hyphens normalize. Aliases include peanuts, eggs, soya and tree nuts. Results are unique sorted codes. Unsupported declarations fail validation.
- `budget` is a nonnegative whole number of rupees, stored as integer paise. Zero is a real limit. Omission or null means no profile limit, matching the sample profiles that omit budget.
- Use an exact city name below. Each synthetic default is labeled `Evaluation location, <city>`. Its coordinates are the arithmetic mean of **all** seeded restaurant latitudes and longitudes for that city, separately rounded to seven decimal places, including closed venues. The values below describe the supplied snapshot. A synthetic point does not verify a real delivery destination.

| City | Latitude | Longitude |
| --- | ---: | ---: |
| Bengaluru | 12.9680135 | 77.5870950 |
| Chennai | 13.0689295 | 80.2746715 |
| Delhi | 28.6224840 | 77.2145660 |
| Hyderabad | 17.3892275 | 78.4803605 |
| Mumbai | 19.0589680 | 72.8782220 |
| Pune | 18.5115900 | 73.8744730 |

## Password accounts

| Method and path | Authorization and input | Success |
| --- | --- | --- |
| POST `/api/auth/signup` | Public. Require `name`, `email`, `password` and `city`. Optional `diet` (default veg), `allergens` (default empty), `budget`, `delivery_address`, `lat` and `lng` | 201 token pair |
| POST `/api/auth/login` | Public. Require `email` and `password` | 200 new login and token pair |
| POST `/api/auth/refresh` | JSON `{"refresh_token":"..."}` | 200 replacement token pair |
| POST `/api/auth/logout` | Access bearer. No body required | 204 revokes this login |
| GET `/api/auth/me` | Access bearer | 200 `id`, `name`, `email`, `is_evaluation` |

Use a unique email and a nonblank password of 12–128 characters. Email is normalized to lowercase. Email verification and password recovery are outside this release. Use test accounts only.

```json
{"access_token":"...","refresh_token":"...","token_type":"bearer","expires_in":900}
```

Access lasts up to 15 minutes by default. The login expires after seven days even if refreshed. Serialize refresh requests and replace both credentials together. Rotation immediately invalidates the previous access token. Reusing a signed prior refresh token revokes that entire login, including the latest pair. Log in again following reuse or a lost refresh response. A different login has its own session.

## Profiles and addresses

All routes below require an access bearer. Unknown fields, including ownership IDs, are rejected. PATCH accepts partial objects with at least one field.

| Route | Inputs and results |
| --- | --- |
| GET `/api/profile` | 200 identity plus `city`, `diet`, `allergens`, `budget`, `default_address_id`, `delivery_address`, `lat` and `lng`. Unset values are null |
| PATCH `/api/profile` | Edit `name`, `email` with `current_password`, `city`, `diet`, `allergens`, `budget`, `delivery_address` or coordinates. Returns 200 updated profile |
| POST `/api/addresses` | Require `address_line` and `city`. Optional `lat`, `lng` and `is_default`. Returns 201 with `id` and address fields |
| GET `/api/addresses` | 200 array of the caller's saved addresses, default first |
| PATCH `/api/addresses/{id}` | Edit address fields. Returns 200 with updated address |
| DELETE `/api/addresses/{id}` | 204 with no body. A referenced address can return 409 |

Example account profile change and address creation, respectively

```json
{"name":"Sam","diet":"jain","allergens":["tree nuts"],"budget":500}
```

```json
{"address_line":"Sample building 12","city":"Pune","lat":"18.5115900","lng":"73.8744730","is_default":true}
```

Send both coordinates together, up to seven decimal places, within ±90 and ±180. Responses use decimal strings. Set both to null to clear. Changes to an address line or city clear stale coordinates unless replaced. A profile address edit targets the default and can create one. Changing profile city alone clears an incompatible default while preserving the saved address. When omitted on address creation, `is_default` is true if there is no default. Setting a default updates the profile city. Deleting or unsetting the default leaves no selection.

Evaluation identities have no email or password. Their diet, allergens, city and budget are fixed at issuance. They can manage addresses only in the issued city. To test a different profile, issue a new token.

## Failures and limits

REST errors contain `error.code`, `error.message` and `error.request_id`. Expect 401 for invalid credentials, 403 for forbidden evaluation changes or denied MCP Origin, 404 for missing or foreign addresses, 409 for duplicate email or conflicting writes and 422 for invalid input. Missing, expired or revoked access receives `WWW-Authenticate: Bearer`. MCP protocol errors follow the SDK after authentication.

Fixed one-minute limits per connecting IP default to 10 each for signup, login and refresh, 120 for evaluation issuance and 300 shared for other API and MCP calls. Limits count failed requests. A 429 includes `Retry-After` in seconds. Health checks and CORS preflight are exempt. See [security](SECURITY.md) for deployment assumptions.
