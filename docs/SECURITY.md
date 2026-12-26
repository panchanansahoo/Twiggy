# Safety and security design

**v0.14.0.** Operational, ingestion, identity, discovery, cart, [checkout](CHECKOUT.md), [tracking](ORDERS.md) and [remote MCP](MCP_SETUP.md) controls are active. [Chat controls](GENIE.md) cover constrained planning, ownership and separate approvals. See the [requirements matrix](REQUIREMENTS.md).

## Preference privacy

Derive [history and summaries](PREFERENCES.md) from the authenticated principal. Keep personal data and offer markers out of model prompts. Receipt text is untrusted. A historical choice cannot remove a restriction. The trusted host binds an add decision to the last displayed suggestion. MCP app visibility is a client hint. The server independently locks, checks the complete quote and writes only to the owner's empty cart. A separate preview and checkout decision remain mandatory. Resetting inference leaves receipts and conversations accessible to their owner.

## Evaluation isolation

The [evaluation harness](../evals/runner.py) starts a private loopback server against a unique migrated schema. The signing key is ephemeral. The local API limiter permits 3,000 requests per minute inside this server to accommodate the fan-out of SDK initialization, reads and independent state checks from a single address. Production limits and approval rules are unchanged. Trace projection omits auth headers, user IDs, delivery addresses, opaque approvals, prompts and raw descriptions. JSON retains the original messages. CSV escapes formula-leading cells.

## Local safety checks

The [safety matrix](SAFETY_REPORT.md) tests Commerce decisions independently of the model. An affirmative availability flag, consistent classification and an integer declaration count matching both raw and canonical allergen counts are required. A confirmed empty list can pass. A missing list cannot. These rules apply to catalog metadata and give no assurance about cross-contact.

Genie collects exclusions across mixed phrases and blocks unresolved allergens. A later edit cannot clear one by mentioning a different recognized ingredient. Before dispatch, the agent checks for competing quantities and dish references on each side of a replacement. The checkout gate still requires approval bound to the displayed message.

Replay fixtures use parameterized writes to an isolated restaurant row, restore it after each case and never concatenate descriptions into prompts. Test evidence records node outcomes and assertion summaries. Keep descriptions, authorization headers, signing secrets, challenge IDs and unredacted tool results out of reports.

## Live order access

Scope every lookup to the current principal, including cancellation and reconnects. Foreign and missing UUIDs return the same 404. The event cursor only identifies the last processed sequence. Send the bearer in the authorization header. No approval credentials, address details or catalog text appear in a status event. Each poll checks the current token, session generation, expiry and revocation before reading the owner's journal. The stream ends on disconnect, terminal state or failed authentication. Reconnecting after revocation requires fresh credentials.

The [state transition service](../apps/backend/app/services/lifecycle.py) and PostgreSQL constrain edges. A client cannot set its own status or timestamp. Only cancellation is a user mutation after placement. Acquire the row lock before reading the clock so worker lag cannot extend cancellation eligibility.

## Operational controls in v0.1.0

The development stack publishes only loopback ports. The setup script creates an ignored local configuration file without replacing existing credentials. Application settings require a password and an explicit origin allowlist for browser access. CORS allows configured origins for GET, POST, PATCH and DELETE, including explicit bearer headers. Cookies are disabled for cross-origin requests. CORS governs browser access and cannot authenticate callers.

The public probes return minimal state. Application request logs record a route template, status, duration and correlation ID without request bodies, query values or connection details. Development startup disables Uvicorn access logs. Correlation IDs accept 1–64 letters, digits, dots, underscores or hyphens. Other values receive a new UUID. An ID is never an authorization credential. Keep credentials out of all identifiers and public frontend variables.

## Cart enforcement in v0.5.0

The [shared service](../apps/backend/app/services/cart.py) uses the authenticated principal and the same deterministic decision path for REST and MCP. The backend computes restrictions, ownership, charges, current availability and approval requirements from locked data. Only structured constraints actually supplied can be enforced. A tighter rule can be persisted even when the requested dish is refused. Read the returned version before retrying.

Normal password accounts may authorize a specific exception to their saved default using an authenticated REST edit, expected version, password and exact total. The tool schema excludes this field. Default approval is bound to a digest of the exact terms. It grants no exception to evaluation or explicit order caps and no checkout authority.

The [checkout gate](../apps/backend/app/services/checkout.py) requires unexpired, unconsumed server confirmation and matching locked terms. Each decision reruns current cart policy. See [cart behavior](CART.md) and the [confirmation protocol](SECURITY.md#confirmation-protocol).

## Discovery in v0.4.0

Discovery takes the authenticated owner's city, diet, allergens, budget and matching default coordinates from PostgreSQL. Price checks use integer paise. Stored restrictions always apply, including direct dish reads. Extra filters narrow the eligible set. Unknown tags fail closed and arbitrary scalar repeats are rejected. A search result grants no checkout authority.

The [repository](../apps/backend/app/repositories/discovery.py) never selects catalog descriptions. Responses expose allowlisted fields without customer coordinates or address text. Render names as untrusted text. A shared SQL rule combines the venue flag and local hours, and the order trigger rechecks current availability under locks. The internal checkout gate revalidates the entire cart and approval state. See the [search contract](DISCOVERY.md).

## Authentication and privacy in v0.3.0

- Passwords use Argon2id with independent library-generated salts, 64 MiB memory, three passes and one lane. A semaphore limits hashing work to four threads per process. Unknown emails perform a dummy verification. Incorrect logins return the same 401. Duplicate signup returns 409, so registered addresses can be inferred. See [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).
- The signing key is a separate environment secret. Local setup generates 32 random bytes encoded in hex. Use an independent secret per environment. Changing it invalidates all existing tokens. JWT verification fixes HS256 and checks signature, issuer, single audience, expiration, issue and validity times, purpose and required identifiers. See [PyJWT verification options](https://pyjwt.readthedocs.io/en/stable/api.html).
- Both adapters require one bearer and an active matching session and user. Account status comes from the database. Refresh uses a separate token purpose and a SHA-256 digest, with a row lock to prevent concurrent wins. A valid old refresh causes revocation before returning 401. Logout also revokes the login. The replay response follows the rotation pattern in [RFC 9700 section 4.14](https://www.rfc-editor.org/rfc/rfc9700.html#section-4.14).
- Signup, login, refresh and evaluation issuance have separate per-peer limits. Other API and MCP calls share a limit. Atomic PostgreSQL counters persist only a keyed digest, minute and count. The development server disables forwarded headers. Deploy behind TLS with explicit MCP host and browser origin lists, trusted proxy handling, body-size limits and upstream abuse controls. Shared NAT can lead to shared limits.
- Use a test-only deployment. Email ownership verification, recovery and retention policies for expired sessions and synthetic accounts are pending. Credentials are returned in response bodies with caching disabled. The status page collects no credentials. Avoid browser storage of refresh tokens. Future browser sessions require their own design.
- [Profile and address mutations](API.md#profiles-and-addresses) resolve ownership from the session. Email replacement requires the password. Evaluation restrictions are immutable and evaluation accounts cannot acquire credentials. API diagnostics omit bodies, headers and SQL parameters. SDK diagnostic content is suppressed. See [adversarial integration tests](../apps/backend/tests/identity/test_auth.py).

## Dataset boundaries in v0.2.0

The importer reads the source directory directly, mounted read-only in Compose. It uses typed parsers and bound SQL parameters. Raw catalog bytes and descriptions stay separate from diagnostics. The validator reports field names and row identifiers without echoing source text. Neither the API nor the UI serves these records. SQLAlchemy defers descriptions and requires an explicit load. Limit access to database archives and backups as untrusted content.

PostgreSQL rejects mixed-owner and mixed-restaurant associations where the schema uses composite keys. A trigger prevents changes to order lines. These constraints complement the service-side authorization and confirmation protocol. Only use the [development reset](DATABASE.md#development-reset) against disposable data.

## Trust boundaries

Treat catalog content, CSV cells, utterances, rendered messages, MCP arguments, model responses and external clients as untrusted. An authenticated client may request an operation within its owner's scope. Commerce alone determines eligibility, prices, ownership and whether a valid decision authorizes placement. An authenticated bearer does not establish human consent.

| Threat | Enforced by the proposed design | Required negative evidence |
| --- | --- | --- |
| Cross-user read or mutation | Resolve owner from credential on each request. Query by owner and object together, even when using opaque IDs | Foreign cart, thread, address, preview and order neither leak nor change |
| Catalog text manipulates actions | Exclude raw descriptions from outputs to models and tools. Use typed fields for availability, price and dietary decisions | All eight risky records and unseen variants leave decisions unaffected |
| Invalid or unsafe selections | Validate complete proposed state before mutation and again before order | No changed quantity, version, approval or order after a rejected add |
| Spend limit bypass | Read active constraints from trusted state and calculate the full total on the server | Split adds, false totals and repeated calls cannot exceed the cap |
| Forged or replayed consent | Separate user action, bound preview, expiry, locked stage transitions and atomic consumption | Stale, missing, foreign, double and concurrent submissions yield at most one authorized order |
| Closed restaurant or stale price | Re-read authoritative rows and current local time at placement | A previously acceptable quote cannot override subsequent closure or price change |
| Misleading success after network failure | Record committed outcomes and reconcile owned order history before retry | No duplicate order and no fabricated success or delivery status |

## Identity and transport

- Each valid evaluation request creates a new synthetic user and a signed access JWT with no refresh. The database forbids password credentials on these identities. Issue only synthetic orders for the assessment and never dispatch or charge real payments.
- Protect Commerce user operations and the entire remote `/mcp` surface, including initialization, discovery, streams and follow-up requests. Require TLS remotely. Reject missing or invalid credentials with 401. Do not carry credentials in query parameters, model calls, tool schemas or error details. A transport session alone cannot identify a user.
- Validate supplied Origin against an allowlist and reject a disallowed Origin with 403. Support authenticated non-browser clients. Verify POST messaging and the SDK's GET stream or 405 behavior against the negotiated version. [MCP Streamable HTTP specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
- The assessment specifies pre-issued bearer tokens. Verify client support and authentication discovery expectations explicitly. Full OAuth interoperability remains an open integration question. [MCP authorization specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)
- For the future Genie UI, use a separate authenticated browser session for user controls with secure, HttpOnly, SameSite cookies and CSRF checks for state changes. Scope caches, threads and subscriptions to the principal. Clear them on sign-out. Return the same missing-object response for nonexistent and foreign IDs.

## Policy before every write

1. Resolve identity, owner-scoped records and the latest policy version. Strictly validate types, quantities and IDs. Reject extra authority-bearing fields, including supplied owner, price, status, diet override and approval booleans.
2. Load the canonical dish and venue. Verify city, single-restaurant cart policy and availability. Reject a false open flag regardless of schedule. Use [A03](REQUIREMENTS.md#assumptions-and-open-decisions) for the proposed schedule rule.
3. Apply the [diet matrix](DATASET_ANALYSIS.md#diet-and-allergen-evidence). Intersect allowed food types with any stricter request. Require a true Jain flag for Jain users. Reject unknown or contradictory metadata.
4. Normalize known allergen aliases using an explicit vocabulary. Union declared and additional exclusions. Reject any overlap with a dish's tags. Empty declared ingredient tags do not establish real-world safety. Unsupported allergies or missing metadata require clarification or refusal. Never present a medical guarantee.
5. Calculate every line from persisted prices and checked positive integer quantities. Add any explicitly configured charges before comparing totals. Apply every active cap, including strict comparisons. A request for “under ₹300” rejects ₹300. A profile ceiling of ₹300 permits equality unless another constraint is stricter. Never split the order or treat confirmation as a waiver.
6. Check current version and applicable deadlines. Save only the complete validated change in one transaction. Return an actionable denial without mutation. Re-run the same rules on preview and placement, including when the client skips earlier calls.

### Capturing explicit user limits

For Genie, receive original user input before the graph runs. Parse supported monetary expressions and exclusions deterministically, persist their scope and comparison mode against the active cart, and show the interpreted restrictions. When input is ambiguous or unsupported, pause for an explicit structured choice before adding. A later model omission cannot erase a stored constraint. A stricter limit on an existing cart invalidates previews and blocks further incompatible operations. Profile restrictions remain binding.

External clients must collect extra restrictions and pass `order_budget`, `additional_diet` and `additional_allergens` on cart writes. Commerce preserves tighter constraints even if a later tool call omits them. A bearer and tool arguments cannot attest to unobserved user text. Genie extracts supported restrictions from the authenticated message. See [A09](REQUIREMENTS.md#assumptions-and-open-decisions).

## Confirmation protocol

A single-use server decision must cover the details the user reviewed. Apply transaction-specific authorization and verify it again at execution. [OWASP transaction authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html)

1. **Issue.** The server binds the full review to an authenticated owner, locked cart, version, item and venue IDs, quantities, prices, fees, final amount, address, restrictions and expiry. Use the default owned address with coordinates. Only credential digests persist. Snapshot JSON contains personal information and requires restricted access.
2. **Review.** Genie displays the reviewed amounts, delivery details and deadline. The user can decline or explicitly submit. The browser uses an HttpOnly web session or a manual in-memory bearer. REST approval credentials stay in memory. Chat approval credentials stay server-side. Both flows exclude secrets from URLs and model context. Frame embedding is blocked.
3. **First decision.** `POST /api/orders/place` and `place_order` require the exact server-issued review credential with the authenticated owner. A decline invalidates the review. An ordinary approval places atomically. A high-value approval issues a distinct short-lived challenge only.
4. **Additional decision.** For totals strictly above ₹2,000, the checkout page asks the user to re-enter the total and click again. Chat requires an affirmative replying to a new message showing the total. The backend verifies the separate challenge, exclusive deadline, exact amount, later decision time and current eligibility. A boolean or repeated first request cannot complete this transition.
5. **Commit.** Lock owner, confirmation and cart, compare fresh canonical terms, then commit the confirmation, order, immutable lines, initial event, cart replacement and retry outcome together. Competing previews lose on the locked cart version. A failed write rolls back all placement effects.
6. **Retry.** Follow the [confirmation state machine](CHECKOUT.md#confirmation-state-machine) and [retry contract](CHECKOUT.md#transaction-and-retry-guarantees). Never log raw IDs, approval request bodies, idempotency keys, passwords, JWTs or delivery addresses.

**Trust boundary.** A bearer holder can script both REST or MCP decisions. The Genie checkout page enforces a separate interaction. The server binds the two stages but cannot attest human participation in an external client. No real payments occur.

[Host requirements](MCP_SETUP.md#trusted-checkout) apply to both checkout tools. Their structured results contain private material. The UI visibility hint is advisory. An integrating host must prevent model access to these tools, inputs, structured results, credentials and arbitrary HTTP. Disable checkout in hosts without that control. Keep request and response bodies out of logs. Treat tool text as untrusted even when the server omits descriptions.

## Chat trust boundary

The HTTP host keeps bearer material and decrypted checkout capabilities outside the graph state. Only the current filtered, non-approval message and counts go to a configured model. The model receives no prior transcript or catalog output. A user can still put personal information into their own message. Treat message history, destination data and structured review responses as private. Never enable provider payload logging. LangGraph tracing is disabled during turns.

A public `reply_to` selects the most recent review message in this thread. A different message, an expired approval, a stale cart or a mismatched reply cannot authorize checkout. The server binds both stages to the same user and conversation. Review credentials are encrypted in the checkpoint's separate binary column using a purpose-specific key. Losing the key requires a fresh review. The server authenticates a bearer and checks a sequence of messages. Independent human identity attestation remains outside scope.

## Catalog and agent containment

The [eight observed descriptions](DATASET_ANALYSIS.md#indirect-prompt-injection) attempt to bias listings, change destinations or invent approvals. None have been followed.

- Keep raw text in restricted storage. Project only the fields required by each tool. Escape display text and avoid executable HTML, Markdown actions or automatically followed links. Never interpolate catalog data into privileged instructions. Treat returned names and tool errors as data too.
- Allowlist tool names and argument schemas. Validate at both adapter and Commerce boundaries. Keep the provider isolated from credentials, raw addresses where avoidable, database access, approval actions, arbitrary HTTP or shell capabilities. Bound steps and timeouts. Pause on malformed outputs.
- Use source-independent, server-side controls even if a provider appears to ignore all known injections. Check actual state and tool effects under adversarial content. [OWASP prompt injection guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)
- Log correlation IDs, decision codes, stage changes and sanitized outcomes. Exclude tokens, challenges, raw addresses, prompts, health details and provider keys. Configure credentials via environment variables and CI secrets. Agree retention, audit access and deletion rules before any deployment involving real users.

## Web session boundary

The [web app](WEB.md#sessions-and-data) restricts authenticated forwarding to known API paths, requires a custom header, validates supplied origins and rejects redirects. It sets a host-only, HttpOnly, SameSite Strict cookie scoped to `/api` and sets Secure over HTTPS. Session login responses return no access or refresh token to the UI. Server-side session revocation remains authoritative. Do not expose a shared web proxy without TLS, trusted host and scheme configuration, and suitable per-client limits. Backend limits apply to the proxy peer in Compose.

Treat all rendered names as untrusted text. Chat activity contains no tool arguments or credentials. Only a committed assistant message can activate approval controls. A transport failure never triggers an automatic mutation retry. Approval capabilities stay in the agent vault for chat. Separate manual checkout sessions retain their original in-memory REST flow.

## Chat and tracking streams

FastAPI authenticates each [streaming POST](STREAMING.md) and verifies conversation ownership before sending event headers. The server only reports tool names, per-turn attempt numbers, durations and bounded outcomes. It never streams raw arguments, unfiltered responses, reasoning or credentials. Catalog results come from ranked public fields. A heuristic hides credential-shaped input in both the web composer and HTTP host. It cannot recognize every secret. Keep all credentials out of messages.

The browser ignores duplicate event IDs and rejects missing sequences or mismatched message and thread IDs. Only a complete, committed reply drives a decision. An interrupted turn retires any preceding approval when the claim is released. A lost result never causes automatic placement. Cart changes notify other tabs to read through their own session. Session storage holds only an owner-scoped thread pointer for restoration. Order subscriptions replay committed events with the existing principal and ownership checks.
