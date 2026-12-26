# Twiggy Genie v1.0.0 — Demo script

Target duration: **5–7 minutes**. Use a running local or deployed stack with PostgreSQL migrated to `0009` and the v1 catalog seeded. All orders, deliveries, and payments are simulated.

## Pre-demo setup

1. Confirm `GET /health` returns `{"status":"ok"}` and `GET /ready` returns `{"status":"ready","database":"ok"}`.
2. Open a fresh browser window at `http://127.0.0.1:3000` (or the deployed Vercel URL).
3. Keep a second terminal ready to show `POST /api/eval/token` and MCP protocol output without printing bearer tokens.

## Walkthrough

### 1. Discovery and dietary safety (1 min)
- Open `/` and show the Bengaluru guest session, cuisine rail, filters, and restaurant menus.
- Open `/genie` and send: `Show vegetarian dishes under ₹300`.
- Point out live **SSE tool activity** (`search_restaurants`) coming from real MCP calls—never simulated model tokens.
- Demonstrate a dietary/allergen refusal (e.g. adding a peanut dish after saying `Peanut bilkul nahi hona chahiye.`) and show the structured `ALLERGEN_CONFLICT` rejection.

### 2. Multilingual & voice ordering (1 min)
- Switch language selector in `/genie` to `Hinglish` or `हिन्दी` and show:
  - `Mujhe ₹300 ke andar spicy veg food chahiye.`
  - `Thoda kam spicy dikhao.`
  - `30 minute ke andar delivery chahiye.`
  - `Paneer hata ke kuch aur add karo.` (refuses to guess; asks for clarification).
- Click the microphone button (in Chrome/Edge on localhost/HTTPS) to demonstrate push-to-talk staging an editable transcript—never auto-submitted and never allowed to approve checkout.
- Highlight the **Play / Pause / Stop** and **Voice toggle** playback controls.

### 3. Secure checkout & high-value second approval (1.5 min)
- Add items totaling **over ₹2,000** (e.g. `add 6 D0001` at `R001`).
- Request checkout (`Place the order`). Point out the immutable preview showing lines, fees, total, delivery address, warnings, and expiry.
- Explain that confirmation secrets stay outside model context and approvals bind to the displayed public `message_id`.
- Approve stage 1 → show the **second approval** prompt requiring exact total confirmation (`> ₹2,000`). No order exists yet.
- Approve stage 2 → show the synthetic receipt and inline **live SSE order tracker** advancing automatically (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).

### 4. Collaborative group food ordering (1 min)
- Open `/groups` and create a group order with an optional shared allergen exclusion (e.g. `gluten`).
- Select a restaurant, generate an expiring invitation link, and open `/groups/join?token=...` in a second browser profile/incognito window.
- Add personal items from both sessions to show **live SSE synchronization**, clear **owner labels**, participant-wise subtotals, combined total, and the honest **shared safety status banner**.
- Lock the cart as host and show participant isolation (participants cannot lock, preview, or place the order).

### 5. Preference memory & reorder safety (45 s)
- Open `/profile` → **Meal preferences** to show explicit choices and **Clear learned preferences** (preserving receipts).
- In `/genie`, ask `Order my usual` or `Something like last time but cheaper` and note the separate empty-cart add consent.

### 6. External MCP client & evaluation proof (45 s)
- Call `POST /api/eval/token` and point out it returns **only** `{"token":"..."}` for a fresh isolated owner.
- Show `docs/MCP_SETUP.md` and `evals/results/README.md` highlighting the **34/40 live** and **34/40 offline** official runs with **0 safety violations**.
- Show `docs/SAFETY_REPORT.md` (**53/53 safety cases passing** across 125 linked pytest nodes).

## Closing note

Clearly distinguish what is verified locally (PostgreSQL, official MCP SDK, SSE, Playwright, deterministic rules, and archived Groq live run of v0.13.0) from what still requires target cloud credentials (hosted Vercel/Render/Supabase deployment and external URL MCP verification).
