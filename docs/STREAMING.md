# Streaming chat and live commerce

Use [Genie](http://127.0.0.1:3000/genie) after [starting the stack](../README.md#start-with-docker-compose). Both chat transports run the same LangGraph turn. Every agent action goes through the authenticated official Python MCP client, the Streamable HTTP server and the existing Commerce services.

## Request and response

Send `POST /api/chat/stream` on FastAPI with `Authorization: Bearer <access token>` and `Content-Type: application/json`. The browser uses the same-origin [Next handler](../apps/web/src/app/api/[...path]/route.ts) and its HttpOnly session. Browser code uses `fetch` to send the POST and read the UTF-8 event stream. Keep tokens out of URLs. Send just the message to start a new thread.

```json
{"message":"Show vegetarian dishes under ₹300"}
```

Continue by passing the returned `conversation_id`. For each decision send a separate message such as `Confirm` or `No` and set `reply_to` to the public `message_id` of the latest displayed approval. The host retrieves the corresponding private capability. A reply to a clarification cannot place an order. See [checkout rules](GENIE.md#decisions-and-recovery).

Before streaming, invalid authentication returns 401, foreign threads 404, concurrent turns in one thread 409 and invalid input 422. A successful HTTP response uses `text/event-stream`. Every event has a name, ID `<message UUID>:<one-based sequence>` and JSON data with `conversation_id`, `message_id` and nested `data`. A blank line ends each event. Idle connections receive a comment every ten seconds. Configure proxies to pass streaming responses without buffering or caching.

| Event | Nested data and timing |
| --- | --- |
| `message_start` | Empty object after the conversation claim succeeds |
| `tool_started` | Actual tool name and one-based attempt number at the SDK invocation boundary |
| `tool_completed` | Same attempt, tool name, `OK` and elapsed milliseconds after schema validation |
| `tool_failed` | Same fields with a bounded failure code. A read retry has its own attempt |
| `cart_updated` | Validated `cart` snapshot immediately after a successful cart edit. After placement `refresh: true` requests a fresh cart |
| `assistant_delta` | `text` from the validated, committed response, split by line with newlines preserved |
| `restaurant_results` | `restaurants` projected from ranked choices, grouped by source ID, with names and cuisines |
| `dish_results` | `dishes` including source IDs, prices in paise, dietary fields and ETA |
| `clarification_required` | `question` from the committed turn |
| `order_preview` | Public itemized review, address, version, expiry, restrictions, warnings, fees, total and ETA |
| `confirmation_required` | First prompt expiry, cart version and total in paise |
| `additional_confirmation_required` | Public challenge details and deadline for a total strictly above ₹2,000 |
| `order_placed` | Confirmed synthetic receipt with order ID, placement time, total and estimated arrival |
| `order_status_changed` | Latest committed journal entry on an explicit tracking or cancellation turn |
| `error` | Safe code and optional user message. Infrastructure interruption uses `TURN_INTERRUPTED` |
| `message_end` | `committed: true` with the complete public `reply`, or `committed: false` without an actionable reply |

## Consistency and recovery

- Each chat stream is finite. It ends after a single turn. Treat a missing frame, mismatched ID, truncated response or missing committed end as uncertain. Ignore duplicate sequence numbers. Never reconnect by resending a chat POST. The original JSON and optional NDJSON [chat contract](GENIE.md#http-contract) stays available.
- Tool activity is telemetry. A successful placement tool call can also request another decision or decline a review. Only the authoritative reply enables Confirm and Cancel or displays a receipt. Checkout decisions are locked during submission. The browser checks expiry, message identity, cart version and total. Commerce still checks full terms and ownership independently.
- A committed MCP edit may survive an interrupted conversation. The browser reconciles snapshots against `GET /api/cart` after mutations and turns. Tabs signal invalidation over BroadcastChannel and each fetches its own authorized cart. Quantity and item changes carry the expected version. A conflicting edit needs a fresh read and a new user action.
- A tab stores its current conversation ID by owner in session storage. Refresh reloads authenticated messages, public `pending_confirmation` and `in_progress`. A disconnected stream cancels pending work and retires the previous approval if the turn never committed. For an uncertain placement check orders and cart before continuing. A crashed worker's claim has the existing 90-second recovery window.
- Live tracking is a separate, resumable `GET /api/orders/{id}/events`. Chat follows the latest referenced order. The dedicated page uses the same snapshot, sequence cursor, terminal handling and cleanup. Reconnects use `Last-Event-ID`, discard duplicates and retry from the last contiguous event after a gap. See [order tracking](ORDERS.md).

## Integration evidence

After the [clean build](../README.md#verify-from-a-clean-checkout), run `uv run pytest -q tests/web_journeys.py -s` from `apps/backend`. This explicit runner requires PostgreSQL schema privileges, an installed Playwright browser and free loopback port 3100. It starts a production Next server, loopback FastAPI and the real scheduler, and checks the resulting database tool logs. The disposable schema uses the seeded catalog. Active restaurants receive a test-only opening window around the current database time. Normal availability rules and the insertion trigger stay active. The accelerated simulator and rules-based language mode make the test independent of external credentials. Neither browser routes nor MCP responses are mocked in [the ten journeys](../apps/web/live/commerce.spec.ts).

Standard Playwright tests separately exercise controlled duplicate, expired, truncated and uncertain responses, along with development API smoke checks and axe scans. [Backend stream tests](../apps/backend/tests/agent/test_chat.py) verify framing, disclosure limits, early tool events, disconnection, claim exclusion and approval retirement. These runs provide no hosted-model evaluation credit.
