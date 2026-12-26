# Ordering with Twiggy

[Start and seed the stack](../README.md#start-with-docker-compose), then open [Twiggy](http://127.0.0.1:3000). Checkout and delivery are simulated. No money changes hands.

In **Profile → Meal preferences**, save your preferred cuisine, spice level or favorite restaurant. **Clear learned preferences** resets future suggestions while keeping your choices and receipts. Ask Genie for your usual to see an itemized quote. **Add meal to cart** is separate from checkout. See [meal preferences](PREFERENCES.md).

## Routes

| Path | Journey |
| --- | --- |
| `/` | Landing and home. Ask a food question, explore the cuisine rail, filter restaurants or open a menu |
| `/explore` and `/restaurants/[id]` | Search the real catalog, sort by price, rating or ETA, save favourites on this device and inspect dishes |
| `/signup`, `/login` and `/onboarding` | Create an account, choose diet, allergens and budget, then add a default address |
| `/profile` and `/addresses` | Edit preferences and manage addresses. Enter coordinates or allow the browser to locate you. The browser only requests permission after you choose that option |
| `/genie` | Use one of six suggestions or type a request. Recent chats reopen the last 100 messages of a saved thread. The sidebar lists up to 30 recent threads |
| `/cart` and `/checkout` | Update quantities, review the total and delivery details, decline or confirm the order. Checkout above ₹2,000 asks you to re-enter the exact total |
| `/groups`, `/groups/join` and `/groups/[id]` | Create or join a [collaborative group order](GROUPS.md), share expiring invite links, add personal items with live SSE sync, and complete host-only checkout |
| `/orders` and `/orders/[id]` | Inspect history, open the live timeline, reconnect or cancel while eligible |
| `/mcp-guide` and `/status` | Connect an external MCP client or inspect API and database health |

## Sessions and data

Home, Explore, menu and Genie can provision a fresh [evaluation user](API.md#evaluation-contract) when no session exists. Guests start in Bengaluru with the city's synthetic address, all foods allowed, no budget and no declared allergies. The location control can start a different guest city when the cart is empty. Signing in or changing city replaces the guest session. Its history, cart and preferences do not transfer. Store permanent restrictions on a registered account. Menu labels show declared allergens. Cross-contact is unverified.

The [web handler](../apps/web/src/app/api/[...path]/route.ts) exchanges backend credentials for an HttpOnly session cookie on `/api`. The browser sends `X-Twiggy: web` to the same origin. A supplied Origin must match scheme and host. The handler uses `TWIGGY_INTERNAL_URL` in Compose and otherwise falls back to `NEXT_PUBLIC_API_BASE_URL`. Keep these URLs credential-free. Preserve host, scheme and unbuffered streaming at a reverse proxy. Cookie expiry or backend revocation requires a fresh sign-in. Favourites use per-owner restaurant IDs in device storage. Account changes notify other tabs on the same origin.

For a separate manual bearer session, open [Orders](http://127.0.0.1:3000/orders) or [Checkout](http://127.0.0.1:3000/checkout) in a clean browser context, before guest browsing. These existing forms use direct API requests. Keep tokens out of URLs and chat.

## Genie and review

The [chat transport](../apps/web/src/lib/chat.ts) reads [authenticated SSE](STREAMING.md). Activity follows the start, completion and failure of each MCP attempt. A waiting indicator is separate from those observations. The backend sends validated text after the turn is saved. Chat renders plain text, dietary badges, structured options, a review, challenges and tracking from those responses. The app never simulates model tokens or infers an order outcome from activity. [Voice ordering and multilingual controls](VOICE.md) use the browser Web Speech API to stage editable transcripts without auto-submitting or approving checkout. Configure a server-side key for [hosted inference](GENIE.md). Otherwise English and supported Hindi/Hinglish/Bengali quick commands remain available.

Review in Genie requests a fresh preview in the current conversation. Check quantities, total, address, warnings and expiry. Each decision is a new message bound to the latest approval prompt. Above ₹2,000 review the separate challenge before approving again. Changes to the cart invalidate the review. After a lost connection, inspect order history and the cart before repeating an action.

## Design and verification

Plus Jakarta Sans and generated WebP food illustrations are local assets. The images represent cuisines and dishes, independent of the actual kitchens. Names, prices, timing, ratings and eligibility come from the backend. The app uses the bright brand orange for identity, deeper orange on text and controls, and reduced motion when requested. Native dialogs handle focus and Escape. On narrow screens the cart opens above the bottom navigation and chat keeps the composer in view.

[Verification commands](../README.md#verify-from-a-clean-checkout) run the production build and Playwright. [Experience tests](../apps/web/tests/experience.spec.ts) capture home, menu and chat at 360, 390, 768, 1024 and 1440 CSS pixels under `apps/web/test-results`. They check page width, keyboard dismissal and selected axe WCAG 2.0 and 2.1 A/AA rules. Automated scans cover sampled states. They cannot establish full accessibility conformance.

The account, discovery, streaming, history and cart journeys use the running backend. Cart checks respect the time of day and exercise closed menus when no venue is open. The standard suite includes controlled high-value and expired-session responses. A [separate suite](STREAMING.md#integration-evidence) covers both approvals and ten real workflows through the backend, SDK and PostgreSQL. The standalone review and replay suites also use fixtures. Browser runs create synthetic accounts in the configured development database. Use a dedicated test stack for clean runs.
