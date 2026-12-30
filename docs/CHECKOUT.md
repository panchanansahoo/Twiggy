# Secure checkout · v0.6.0

All orders are synthetic. No payment, dispatch or real delivery takes place. Both routes require one `Authorization: Bearer <access-token>` header and accept only JSON commands. Use HTTPS outside local development. The [evaluation token](API.md#evaluation-contract) works directly. Start with an eligible [cart](CART.md) and a default delivery address with both coordinates in the profile city.

## Review in Genie

Open [Checkout](http://127.0.0.1:3000/checkout) after starting [Compose](../README.md#start-with-docker-compose). Use the account that built the cart. In a clean browser context, select **Use an access token** for an existing external session. A fresh evaluation token creates a different owner with an empty cart. Keep credentials out of chat, screenshots and URLs.

1. **Review cart** fetches a fresh preview. Check each line, fees, destination, dietary exclusions, warnings and the expiry countdown.
2. Through ₹2,000 inclusive, **Place order** submits one decision. Above that amount **Confirm order** requests a second challenge and leaves the cart intact.
3. For the second decision, enter the displayed rupee amount with two decimal places and no grouping, then choose **Approve and place order**. **Decline** at either stage ends that review and keeps the items.
4. A lost placement response exposes **Retry same decision**. That repeats the identical request with the same key while this tab stays open. The receipt includes the server order ID. A timeout alone says nothing about whether the order committed. From v0.7.0, open [Your orders](http://127.0.0.1:3000/orders) with the same account to reconcile history or select **Track order** on a receipt. See the [live tracking contract](ORDERS.md).

The [web client](../apps/web/src/app/checkout/checkout.tsx) uses the [web session](WEB.md#sessions-and-data) by default. Manual bearer credentials, REST review secrets and retry keys stay in memory. It renders catalog names as text, never embeds descriptions and never supplies approval secrets to a language model. A browser refresh loses the in-memory retry key. [MCP checkout](MCP_SETUP.md#trusted-checkout) reuses both transactions and maps `idempotency_key` to the REST retry mechanism. A bearer holder can script both steps. The challenge proves sequence and binding. Independent proof of human identity would need an additional trust mechanism. Keep the bearer and approval actions outside model control.

## API

Successful preview, challenge, decline and placement responses use HTTP 200. Send an optional `Idempotency-Key` on each POST. Genie always supplies one. Only the server issues confirmation and challenge IDs. In the examples, angle brackets stand for exact values returned by the server. No user ID, address override, unit price, approval flag or client-generated confirmation is accepted.

### POST /api/orders/preview

Send `{}` to review the active cart, or supply the last observed version to reject intervening edits.

```json
{"expected_version": 1}
```

The service locks the authenticated profile, active cart and lines, reads current catalog rows under shared locks and verifies a matching default address. It reruns the [cart policies](CART.md#eligibility-eta-and-checkout), including current prices, availability, opening hours, allergy metadata, diet and fee-inclusive spending limits. It binds a new review to the current state. A review gives no approval.

| Returned fields | Meaning |
| --- | --- |
| `confirmation_id`, `expires_at`, `cart_version` | Opaque credential, exclusive UTC deadline and current cart version |
| `restaurant`, `items` | Source restaurant ID and name. Each line contains line UUID, source dish ID, name, quantity, unit and line totals in paise, prep minutes and declared allergens |
| `subtotal`, `fees`, `total`, `currency` | Rupees as integers or exact decimal strings, INR only. Use `subtotal_paise`, `fees_paise` and `total_paise` for calculations |
| `delivery_address` | Owned address UUID, line, city, latitude and longitude |
| `eta_minutes`, `estimated_delivery_time` | Longest preparation plus one [travel estimate](DISCOVERY.md#delivery-and-opening-hours), added to the review timestamp. The receipt uses placement time |
| `diet`, `excluded_allergens`, `profile_budget_paise`, `order_budget_paise` | Current effective restrictions and the two budget sources. Missing limits are null |
| `requires_additional_confirmation`, `warnings` | True strictly above 200,000 paise including fees. Warnings cover synthetic fulfillment, cross-contact uncertainty and any second approval |

### POST /api/orders/place

Submit only after the user reviews the preview and explicitly approves. `action` defaults to `approve`. To refuse at either stage send the original ID with `"action":"decline"`. A successful refusal returns `{"status":"declined"}`.

```json
{"confirmation_id":"<from preview>","action":"approve"}
```

For ₹2,001 the first decision returns the following shape. **There is no order at this point.**

```json
{
  "status":"additional_confirmation_required",
  "challenge_id":"<issued by the server>",
  "expires_at":"<UTC deadline>",
  "total_paise":200100,
  "currency":"INR",
  "message":"Confirm this total separately to place the order."
}
```

After the separate user decision, submit a new request with a **new key**. Both the challenge and exact integer paise amount are mandatory together. A challenge from a different preview fails, even for the same cart. When `HIGH_VALUE_PASSWORD_STEP_UP=true` (default `false`), non-evaluation password accounts must also supply `current_password` over REST `POST /api/orders/place` (never accepted on MCP `place_order` or stored in `checkout_requests`); evaluation accounts have no password and remain unchanged. Requests supplying `current_password` (and cart `default_approval` edits) share the stricter `AUTH_LIMIT_PER_MINUTE` limit (`429 RATE_LIMITED` with `Retry-After`) before Argon2id verification.

```json
{
  "confirmation_id":"<from preview>",
  "challenge_id":"<from the first decision>",
  "approved_total_paise":200100
}
```

The successful final response contains `status: placed`, `order_id`, `placed_at`, `total`, `total_paise`, `currency` and `estimated_delivery_time`. An exact retry of that successful placement returns the original receipt, including its timestamps.

## Confirmation state machine

```mermaid
stateDiagram-v2
    [*] --> PendingFirst : successful preview
    PendingFirst --> Consumed : first approval up to 200000 paise
    PendingFirst --> PendingSecond : first approval above 200000 paise
    PendingSecond --> Consumed : later challenge and exact amount
    PendingFirst --> Invalidated : decline or detected drift
    PendingSecond --> Invalidated : decline or detected drift
    PendingFirst --> Expired : preview deadline
    PendingSecond --> Expired : earlier deadline
    Consumed --> [*]
    Invalidated --> [*]
    Expired --> [*]
```

State derives from timestamps on `checkout_confirmations`. A pending review has no `confirmed_at`. A pending second decision has that timestamp and a challenge digest. The second approval must be strictly later. Final approval and `consumed_at` commit together. A terminal decline or detected eligibility drift sets `invalidated_at`. A bad challenge never advances state. Expiration is evaluated on the server at use, including after acquiring locks. No cleanup job is needed for enforcement.

| Setting | Default | Bounds |
| --- | --- | --- |
| `CONFIRMATION_TTL_SECONDS` | 300 | 1–900 seconds from preview |
| `CHALLENGE_TTL_SECONDS` | 90 | 1–300 seconds from first approval, capped at preview expiry |

## Transaction and retry guarantees

- The [checkout service](../apps/backend/app/services/orders.py) serializes each owner on the profile row, then locks the owner-scoped confirmation and current cart state. Each approval rechecks the cart version, UUIDs, restrictions, address details, availability, quantities, current prices, fees, total and ETA against the snapshot and terms digest. Approval cannot overrule a budget or unsafe dish. A newly unavailable dish is excluded even when the restaurant is open.
- A single transaction consumes the confirmation, writes one order, immutable order items and the first status event, marks the original cart ordered, creates an empty active cart at the next version and records any retry outcome. The database checks venue hours again at insert. Failure rolls back all these writes. Competing previews cannot order the same cart twice. No transaction stays open while waiting for the user.
- Keys are scoped to the authenticated user, case-sensitive and 1–128 characters from `A-Z a-z 0-9 . _ : -`. Use a fresh random key for each new operation, including the second decision. After an uncertain result, repeat the same key and command. A conflicting payload or operation returns `IDEMPOTENCY_CONFLICT`. Without a key, a consumed credential returns `CONFIRMATION_REUSED`. A committed receipt remains replayable by its exact key after review expiry. Pending retries revalidate current terms and never extend a deadline.
- [Retry records](../apps/backend/app/services/checkout_requests.py) store only key and command digests, request UUID, owner, confirmation and outcome. Unkeyed credentials use 32 random bytes. Keyed credentials use a fresh random request UUID and HMAC-SHA256 with a domain-separated server secret so a retry can recover the same opaque value. Only credential digests are stored. Signing-secret rotation requires a fresh authenticated review for pending keyed operations. Retention of snapshots and retry records needs a production policy. A referenced address can return 409 on deletion under the [address contract](API.md).

## Rejections and verification

Authentication failures return 401. Invalid shapes, missing credentials, unsupported fields and boolean approvals return 422. A 409 includes the shared `error.code` and correlation ID. Foreign and unknown IDs both return `INVALID_CONFIRMATION`. Expiry, reuse, invalidation and challenge failures use `CONFIRMATION_EXPIRED`, `CONFIRMATION_REUSED`, `CONFIRMATION_STALE`, `CHALLENGE_EXPIRED`, `ADDITIONAL_APPROVAL_REQUIRED` or `INVALID_CHALLENGE`. Cart policy failures keep their specific codes. Changed prices or terms can return `INVALID_CONFIRMATION`. Review current state again after any change.

Run `uv run pytest -q tests/orders` in `apps/backend` with PostgreSQL. The [transaction tests](../apps/backend/tests/orders/test_orders.py) use isolated migrated schemas, real catalog data, concurrent HTTP requests and a forced late SQL failure. [Browser tests](../apps/web/tests/checkout.spec.ts) use controlled HTTP responses to test the approval UI and a lost response independently of opening hours. See [full verification](../README.md#verify-from-a-clean-checkout).
