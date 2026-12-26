# Order lifecycle and live tracking · v0.7.0

For v0.8.0, [MCP tracking and cancellation](MCP_SETUP.md#track-and-cancel) use the same persisted status and cancellation lock as the HTTP routes below.

These are synthetic orders. No payment or courier is involved. [Checkout](CHECKOUT.md) creates the order, initial deadline and first history event in one transaction. Use **Track order** on the receipt or open [Your orders](http://127.0.0.1:3000/orders) with the same account or evaluation token. Requesting a new evaluation token creates a different owner with no orders.

## States and cancellation

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    DELIVERED --> [*]
    CANCELLED --> [*]
```

Cancellation is allowed **only before preparation**, including the accepted interval. The server locks the owned order, checks the PostgreSQL clock and applies all due transitions before deciding. At the exact preparation deadline cancellation fails. A delayed or offline scheduler cannot extend eligibility. `can_cancel` describes the last committed state and is advisory until the server checks the request.

A repeated cancellation of the same cancelled order returns its existing result with no new event. Cancellation from `PREPARING`, `OUT_FOR_DELIVERY` or `DELIVERED` returns HTTP 409 with `ORDER_NOT_CANCELLABLE`. Both terminal states have no next deadline and cannot advance. The simulation never reopens a cart, issues refunds or edits a checkout receipt.

## Authenticated HTTP contract

Use `Authorization: Bearer <access-token>` on every request, including reconnects. Owner identity comes from the [authenticated session](API.md). All lookups include both owner and order UUID. A missing or invalid credential returns 401. An unknown or foreign order returns 404, including for the event stream. Malformed UUIDs, unsupported query arguments and invalid cursors return 422.

| Route | Success |
| --- | --- |
| `GET /api/orders` | `orders`, `page`, `page_size` and total count `total`. Newest first with UUID as tie breaker. Page numbers start at 1. Page size defaults to 20, range 1–100 |
| `GET /api/orders/{order_id}` | Tracking plus purchased `items`, exact `subtotal_paise` and `fees_paise` and the placement-time `delivery_address` |
| `GET /api/orders/{order_id}/track` | Summary and ordered `history` with one entry per committed change |
| `POST /api/orders/{order_id}/cancel` | No body required. Returns the final tracking object. A committed cancellation is safe to retry |
| `GET /api/orders/{order_id}/events` | `text/event-stream` with status changes and heartbeats. Returns 204 if the terminal event is already acknowledged |

A summary includes `order_id`, restaurant ID and name, uppercase `status`, `can_cancel`, `placed_at`, `updated_at`, `next_transition_at`, `estimated_delivery_time`, `currency`, `total` and `total_paise`. Timestamps are timezone-aware. The checkout ETA retains the original prep-plus-travel estimate. The accelerated simulation uses separate deadlines. The original `POST /api/orders/place` response remains `status: placed` even on an idempotent replay after delivery. Use the tracking endpoint for current status.

## Resuming an event stream

A first connection receives the latest persisted status immediately. Each status event shares its JSON shape with a history entry. The event ID is scoped to one order and equals the increasing sequence number. A client may request all history with `Last-Event-ID: 0`. The example below shows a second event and an idle heartbeat.

```text
retry: 1500

id: 2
event: status
data: {"order_id":"59ed4821-eb12-4b34-a762-a412fad47330","sequence":2,"status":"ACCEPTED","created_at":"2026-12-25T07:15:15Z"}

event: heartbeat
data: {}

```

Save the last processed sequence per order. Reconnect using `Last-Event-ID` with that number to replay strictly later events and then stay live. If the order is active and the cursor is current, the connection waits for changes. Duplicate headers, negative numbers and cursors beyond the latest event fail before streaming. Heartbeats carry no ID and leave the cursor unchanged. The server closes after sending a terminal event. A reconnect acknowledging that terminal sequence receives 204. Clients should stop on terminal state or 204.

Example for a shell with the token and order ID already in its environment. Use `curl.exe` in PowerShell and `curl` in Bash. Avoid storing credential values in shell history.

```powershell
curl.exe -N -H "Authorization: Bearer $env:TWIGGY_TOKEN" -H "Last-Event-ID: 0" "http://127.0.0.1:8000/api/orders/$env:ORDER_ID/events"
```

```bash
curl -N -H "Authorization: Bearer $TWIGGY_TOKEN" -H "Last-Event-ID: 0" "http://127.0.0.1:8000/api/orders/$ORDER_ID/events"
```

The [browser client](../apps/web/src/app/orders/client.ts) streams authenticated fetch responses. It uses the web session proxy or a manually supplied in-memory bearer, reads complete frames across chunk boundaries and reconnects using the last applied sequence. Credentials never enter query strings. The [server](../apps/backend/app/events/orders.py) revalidates the token and session on each poll, scopes events to the owner, and holds no database connection while waiting for network writes or sleeping. Revocation, rotation or expiry ends an active stream. A reconnect needs a valid token. Disconnects end the generator without a per-client background worker. Configure reverse proxies to disable SSE buffering and allow idle intervals longer than the heartbeat.

## Configuration and restart recovery

Set these in the root `.env`, then recreate the backend. Apply [migration 0006](DATABASE.md#upgrade-to-0006) before serving orders. Default transition offsets from placement are 15, 45, 90 and 120 seconds.

| Setting | Default | Meaning |
| --- | --- | --- |
| `ORDER_WORKER_ENABLED` | true | Start one asynchronous scheduler in each enabled API process |
| `ORDER_PLACED_SECONDS` | 15 | Delay before acceptance |
| `ORDER_ACCEPTED_SECONDS` | 30 | Delay from acceptance to preparation |
| `ORDER_PREPARING_SECONDS` | 45 | Delay until departure |
| `ORDER_OUT_FOR_DELIVERY_SECONDS` | 30 | Delay until delivery |
| `ORDER_WORKER_POLL_SECONDS` | 1 | Scan for due orders every 0.05–60 seconds |
| `ORDER_EVENT_POLL_SECONDS` | 1 | Check the journal for each live subscriber every 0.05–60 seconds |
| `ORDER_HEARTBEAT_SECONDS` | 15 | Send an idle heartbeat every 0.1–60 seconds |

Each state duration is a whole number from 1 through 86,400 seconds. Keep configuration consistent across workers. A stored deadline survives restarts and configuration changes. Durations for following steps are read when the preceding transition runs.

The [scheduler](../apps/backend/app/workers/orders.py) uses a PostgreSQL transaction per batch, selecting up to 50 due orders in deadline and UUID order with `FOR UPDATE SKIP LOCKED`. The [transition service](../apps/backend/app/services/lifecycle.py) advances each locked order once per elapsed stage, using the previous deadline as the effective event time. Each step is flushed so a restart that misses three transitions still produces three timestamped events. A database trigger checks the edge and writes a unique sequence in the same transaction. Failed transactions roll back both state and journal. A later worker retries from the last committed deadline. SQL polling costs scale with connected clients and the configured interval. This release makes no large-scale fanout claim.

## Verification

From `apps/backend` with PostgreSQL running, use `uv run pytest -q tests/orders`. [Lifecycle tests](../apps/backend/tests/orders/test_tracking.py) inject instants, interrupt workers, race updates and exercise SQL constraints. [SSE tests](../apps/backend/tests/orders/test_events.py) use an actual Uvicorn socket, authenticated HTTPX streams, replay, cancellation and revocation. [Browser tests](../apps/web/tests/orders.spec.ts) control response timing to cover reconnects, cancellation, sign-in and responsive layouts. See [full verification](../README.md#verify-from-a-clean-checkout).
