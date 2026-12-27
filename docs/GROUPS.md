# Collaborative group food ordering · v0.16.0

Open [Groups](http://127.0.0.1:3000/groups) to create a shared cart and invite others in the same city with an expiring invitation link. Group ordering reuses the existing authentication, deterministic food policies, opening-hours check, and simulated order lifecycle without altering single-user cart workflows.

## Data model

[Migration 0009](../apps/backend/alembic/versions/0009_group_orders.py) adds four tables ([models](../apps/backend/app/models/group.py)):

| Table | Purpose |
| --- | --- |
| `group_orders` | Host, city, selected restaurant, title, lifecycle state (`open`, `locked`, `ordered`, `closed`), optimistic `version`, optional shared diet/allergens/budget, active preview/challenge digests and snapshot, and `placed_order_id` |
| `group_members` | Active or removed members per group (`host` or `participant`), display name snapshot, unique `(group_id, user_id)`, and partial unique index enforcing a single host per group |
| `group_invites` | SHA-256 `token_digest` (raw token returned once at creation and never stored), `expires_at`, `revoked_at`, optional `max_uses`, and `use_count` |
| `group_cart_items` | Per-participant dish lines referencing `(member_id, group_id)` and `(dish_id, restaurant_id)` with positive `quantity` and `UNIQUE(group_id, member_id, dish_id)` |

Existing `carts`, `cart_items`, `checkout_confirmations`, and `orders` schemas are unchanged. When a group order is placed, the transaction creates a dedicated `carts` row with `status='ordered'` (leaving the host's active single-user cart untouched) along with a `checkout_confirmations` record, an `orders` record, and aggregated `order_items` so the placed order immediately supports live tracking, lifecycle progression, and cancellation.

## Permissions

| Action | Host | Participant | Outsider |
| --- | --- | --- | --- |
| View shared cart & subscribe to SSE | Yes | Yes | `404` |
| Select / change restaurant | Yes (when `open`) | `403 HOST_REQUIRED` | `404` |
| Create / revoke invitation links | Yes | `403 HOST_REQUIRED` | `404` |
| Update shared diet / allergens / budget | Yes (when `open`) | `403 HOST_REQUIRED` | `404` |
| Remove participant (and their items) | Yes | `403 HOST_REQUIRED` | `404` |
| Add / update / remove own items | Yes (when `open`) | Yes (when `open`) | `404` |
| Update / remove another member's item | `403 ITEM_NOT_OWNED` | `403 ITEM_NOT_OWNED` | `404` |
| Lock / unlock cart | Yes | `403 HOST_REQUIRED` | `404` |
| Preview checkout & confirm / decline order | Yes (when `locked`) | `403 HOST_REQUIRED` | `404` |
| Close group session | Yes | `403 HOST_REQUIRED` | `404` |

## Authenticated API and SSE

All endpoints live under `/api/groups` and require `Authorization: Bearer <token>`. The web app proxies them through the narrow allowlist in [route.ts](../apps/web/src/app/api/[...path]/route.ts) using the HttpOnly session cookie.

| Route | Purpose |
| --- | --- |
| `GET /api/groups` | List active groups where the authenticated user is a member |
| `POST /api/groups` | Create a new group order (`title`, optional `shared_diet`, `shared_allergens`, `order_budget`) |
| `POST /api/groups/join` | Join using `{ "token": "..." }` (checks digest, revoked, open status, expiry, max uses, and city match) |
| `GET /api/groups/{id}` | Shared cart view with owner-labeled items, participant-wise subtotals, combined payable total, ETA, and shared safety status |
| `PATCH /api/groups/{id}` | Host updates title, shared restrictions, or combined budget |
| `PUT /api/groups/{id}/restaurant` | Host selects restaurant (`clear_items=true` required to switch away from a populated cart) |
| `POST /api/groups/{id}/invites` | Host creates an expiring invitation link (`expires_in_seconds`, optional `max_uses`) |
| `DELETE /api/groups/{id}/invites/{invite_id}` | Host revokes an invitation immediately |
| `DELETE /api/groups/{id}/members/{member_id}` | Host removes a participant and deletes their items |
| `POST /api/groups/{id}/items` | Add a personal item (`dish_id`, `quantity`, optional `expected_version`) |
| `PATCH /api/groups/{id}/items/{item_id}` | Update quantity of your own item |
| `DELETE /api/groups/{id}/items/{item_id}` | Remove your own item (optional `?expected_version=...`) |
| `POST /api/groups/{id}/lock` / `unlock` | Host locks or unlocks the cart for checkout |
| `POST /api/groups/{id}/close` | Host closes the session and revokes all active invitations |
| `POST /api/groups/{id}/preview` | Host revalidates the entire locked cart and issues an expiring opaque `confirmation_id` |
| `POST /api/groups/{id}/place` | Host approves or declines. Totals strictly above ₹2,000 require a second decision with `challenge_id` and exact `approved_total_paise` |
| `GET /api/groups/{id}/events` | Authenticated SSE stream emitting `event: snapshot` whenever `version` changes and `event: heartbeat` when idle |

The browser invitation page `/groups/join#token=...` carries the join token in the URL fragment (stripped from the address bar after reading) and never consumes a token on GET or prefetch; the user must explicitly press **Accept invitation & join**. Legacy `?token=...` links remain supported on paste/landing.

## Safety guarantees

- **Per-owner and shared validation:** Every personal add/update validates against the owner's profile restrictions plus the group's explicit `shared_diet` and `shared_allergens`, dish availability, restaurant opening hours, personal subtotal budget, and combined `order_budget_paise`.
- **Clear ownership and privacy:** Every line carries `owner_member_id`, `owner_user_id`, `owner_name`, and `is_mine`. Private emails, addresses, budgets, and personal allergy lists are not exposed to other participants.
- **No false safety claims:** `shared_safety.verified_for_all_members` is `true` only when the cart is non-empty and every item passes declared diet and allergen checks for **every** active participant. Otherwise Genie explicitly states not to assume shared food is safe for everyone. Cross-contact is always labeled unverified.
- **Confirmation invalidation:** Any mutation to items, members, restaurant, shared restrictions, budget, or lock status increments `version` and clears any pending confirmation/challenge. Preview and placement lock the group, members, profiles (in deterministic order), items, catalog rows, and host address before comparing terms digests.
- **High-value approval (> ₹2,000):** First approval on a combined payable total strictly above 200,000 paise returns `additional_confirmation_required` with a short-lived `challenge_id` and places no order. The second approval must match the exact `approved_total_paise` after `confirmed_at`.
- **SSE isolation:** Every SSE poll re-authenticates the bearer and verifies active membership, terminating immediately if the token is revoked, the member is removed, or the group reaches `ordered`/`closed`.

## Verification

```powershell
Set-Location apps/backend
uv run pytest -q tests/groups/test_groups.py tests/cart/test_cart.py tests/orders/test_orders.py

Set-Location ../web
$env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:3000"
$env:PLAYWRIGHT_CHANNEL = "chrome"
npx.cmd playwright test tests/groups.spec.ts
```

[Backend tests](../apps/backend/tests/groups/test_groups.py) exercise real PostgreSQL transactions, concurrent edits with `expected_version`, revoked/expired/exhausted invites, participant and outsider isolation, shared safety flags, confirmation invalidation, high-value two-stage checkout, member removal, group close, live SSE sync, and single-user cart preservation.
