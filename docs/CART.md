# Cart and deterministic guardrails · v0.6.0

Run [setup, migration and seeding](../README.md#start-with-docker-compose) before using these endpoints. All operations require the [account or evaluation access bearer](API.md). The API and the two [MCP tools](../apps/backend/app/mcp_server/cart.py) call the same [cart service](../apps/backend/app/services/cart.py). Clients cannot choose an owner, quote a price, set a fee, supply a clock or declare a dish safe.

## REST contract

Each successful operation returns HTTP 200 with the updated cart. Use `Content-Type: application/json` for writes with bodies. Unknown fields and unexpected query parameters get 422.

| Method and path | Input and behavior |
| --- | --- |
| GET `/api/cart` | Read fresh totals, ETA and violations. A new user has version 0, no items and no fees |
| POST `/api/cart/items` | Require `dish_id` (catalog ID). `quantity` defaults to one. Repeat additions increment the existing dish line |
| PATCH `/api/cart/items/{item_id}` | Use the cart line UUID from `items[].id`. Set `quantity` to an absolute value, replace via `dish_id`, or both. Omitted quantity on replacement preserves the old count. A replacement into an existing line merges counts and retains the destination line ID |
| DELETE `/api/cart/items/{item_id}` | Remove a line. Optional `expected_version` query parameter |
| DELETE `/api/cart` | Clear all lines explicitly. Optional `expected_version` query parameter. Clearing an empty cart leaves the version unchanged |

A user has one active cart for one restaurant in their profile city. Additions and replacements from a different restaurant are rejected with the existing items intact. Remove all items deliberately to switch. Removal remains available if the restaurant closes or a profile change makes the cart ineligible.

### Example

For a Bengaluru user, these example bodies use R001 dishes. R001 must be available during its local opening hours. Use [discovery](DISCOVERY.md) with `open_now=true` to find current options.

```http
POST /api/cart/items
Content-Type: application/json
Authorization: Bearer <access token>

{"dish_id":"D0001","quantity":1,"expected_version":0,"order_budget":500,"additional_allergens":["peanuts"]}
```

Use the returned item UUID and current version for subsequent requests.

```http
PATCH /api/cart/items/{item_id}
Content-Type: application/json
Authorization: Bearer <access token>

{"dish_id":"D0005","quantity":1,"expected_version":1}
```

### Versioning and restrictions

- POST and PATCH accept an optional `expected_version` in the JSON body. Use that value for compare-and-set updates. A stale request receives 409 with `error.details.current_version`. Reread before retrying. Adding is incremental, so never retry an uncertain unversioned addition blindly.
- PostgreSQL locks the profile first, including on first add, then the active cart, its lines and current catalog records. Unversioned edits serialize. Item quantity must be a JSON integer from 1 through 2,147,483,647, including after aggregation. Booleans and numeric strings fail validation.
- `additional_allergens` is a list of [supported names or aliases](API.md#supported-profiles-and-default-locations). `additional_diet` is one of the four profile diet values. Extra exclusions accumulate by union and dietary constraints intersect. `order_budget` is an inclusive, nonnegative whole-rupee ceiling for the current order. An explicit zero means zero. A larger replacement limit is rejected.
- **Newly submitted tighter rules survive a denied dish.** After ownership, version, syntax and ID validation, a refusal can persist the tighter restrictions alone and increment the version. The response includes the current version. Rejected edits never change lines, quantities or venue. Deleting the last item and clearing also preserve these restrictions. There is no model-facing reset. These rules also narrow later discovery results.
- Restrictions must be provided in structured fields. No component can enforce an unsubmitted instruction from a third-party conversation. Raw text, menu descriptions and names never determine eligibility.

## Pricing and approvals

`subtotal_paise` sums canonical unit prices times quantities. `fees_paise` charges the configured `DELIVERY_FEE_PAISE` once per nonempty cart. The default is zero because the dataset supplies no fee schedule or tax rule. `total_paise` adds both amounts. The extra `subtotal`, `fees` and `total` values use rupees, serialized as integers for whole amounts and exact decimal strings otherwise. Use the paise fields for comparison.

`profile_budget_paise` and `order_budget_paise` remain separate. Explicit order limits and evaluation budgets are hard caps including fees. A normal password account can exceed its default only after a prompt. On `DEFAULT_BUDGET_APPROVAL_REQUIRED`, show the calculated `error.details.total_paise` and ask the user. If they agree, resubmit the edit directly over HTTPS with the returned `expected_version` and a `default_approval` object containing that exact `total_paise` and `current_password`. Never send the password to an assistant. Approval is bound to the resulting terms. It cannot change the saved default, override a hard cap or approve checkout. MCP has no approval parameter.

`required_approvals` is zero for an empty basket, one through 200,000 paise and two above 200,000 paise. `requires_additional_approval` identifies that second case. This counts checkout decisions separately from permission to exceed a default.

## Eligibility, ETA and checkout

The [food policy](../apps/backend/app/guardrails/policies.py) permits veg only for `veg`, flagged vegetarian dishes only for `jain`, veg or egg for `eggetarian`, and known compatible classes for `nonveg`. Every profile still applies allergen exclusions. Unknown classifications, contradictory metadata, unknown allergen codes or a missing or inconsistent source declaration count block the dish. An explicit empty list means zero declared allergens. The snapshot gives no cross-contamination guarantees.

The estimated cart duration uses the longest line preparation time plus one [travel estimate](DISCOVERY.md#delivery-and-opening-hours). This assumes parallel preparation and no quantity scaling. No address, closure or an empty cart yields null ETA. A missing location allows cart building and blocks preview. Handle current `violations` before proceeding. Each line provides its UUID, source dish ID, display name, quantity, prep, declared allergens, unit price and line total.

[Checkout](CHECKOUT.md) locks and validates the whole basket at preview and on each placement decision. A disabled dish causes `DISH_UNAVAILABLE`. An order can commit only with an unexpired, unused server confirmation matching the current owner, cart version, address, safety policies and amount. A successful transaction retires the cart and starts an empty one at the next version. A refusal leaves the items intact.

## Errors and MCP

REST returns `error.code`, `error.message` and `error.request_id` with relevant numeric details for policy denials. The [MCP server](MCP_SETUP.md) offers `add_to_cart`, `view_cart`, `update_cart_item`, `remove_from_cart`, `replace_cart_item` and `clear_cart`. Password-backed `default_approval` is excluded. MCP failures have `isError=true` and the same domain codes in `structuredContent.error`.

Both interfaces return `cart_id` (null before the first mutation), `cart_version` equal to `version`, a nullable `restaurant` with ID and name, and `warnings` alongside the existing lines, totals and violations. Use `items[].id` as the edit target and the last version as `expected_version`. Refresh the cart after a version conflict.

| Status | Examples |
| --- | --- |
| 401, 403 | Missing or invalid access token, invalid default approval |
| 404 | `NOT_FOUND` for a missing dish, absent line or foreign line |
| 409 | `DIET_VIOLATION`, `ALLERGEN_CONFLICT`, `SAFETY_INFORMATION_MISSING`, `BUDGET_EXCEEDED`, `DEFAULT_BUDGET_APPROVAL_REQUIRED`, `RESTAURANT_CLOSED`, `RESTAURANT_CONFLICT`, `CART_VERSION_CONFLICT` |
| 422 | `INVALID_QUANTITY` or `VALIDATION_ERROR` for malformed inputs |
