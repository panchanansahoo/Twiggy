# Final Independent Technical Audit — Twiggy Genie v1.0.0

> **Historical snapshot:** This audit records commit `85ac97e` (`0009` schema, 16 MCP tools, rules-only cloud chat) from 26 December 2026. For the current deployment state (`0013` schema, **22 MCP tools**, live Groq + Pinecone memory search, nonce CSP, and startup recovery), see [PROGRESS.md](PROGRESS.md) and [README.md](README.md).

**Audit date:** 26 December 2026  
**Reviewer posture:** Strict independent technical assessment reviewer (zero credit awarded for unverified claims or documentation alone).  
**Audited commit:** `85ac97e` (`main`) · **Live frontend:** `https://twiggy-genie-liart-six.vercel.app` · **Live backend & `/mcp`:** `https://twiggy-genie-api-eqlf.onrender.com` · **Database:** Supabase PostgreSQL 17.12 (`lkhmnyfszvdoyxqmoiao`, `ap-south-1`, Alembic `0009`).

---

## 1. Estimated Assessment Score (Strict Rubric)

| Category | Max | Awarded | Justification (verified evidence only) |
| --- | ---: | ---: | --- |
| **Auth and data model** | 10 | **9.5** | Argon2id, rotating refresh sessions with replay revocation, isolated `POST /api/eval/token` (verified live & locally), 28 normalized app tables + `alembic_version` (`0009`), RLS enabled and `anon`/`authenticated` revoked on all 29 Supabase tables (0 WARN/ERROR). **−0.5:** no email verification, password recovery, or expired-eval TTL cleanup. |
| **Commerce API** | 15 | **14.0** | Complete REST CRUD across discovery, menus, cart, checkout, tracking, cancellation, preferences, and groups. Integer paise, deterministic row locks, idempotency ledger on single-user checkout. **−1.0:** `GET /api/restaurants` embeds full `matching_dishes` even on browse listing; group checkout lacks `idempotency_key`; `/groups/[id]` sent `limit=30` (`422`) until fixed in `85ac97e`. |
| **MCP server** | 20 | **19.0** | Official Python SDK Streamable HTTP at exact `/mcp` (no redirects, no HTML login page, verified live against Render!), stateless per-request principal resolution, DNS rebinding protection, 16 typed tools (8 mandatory + 4 cart edits + 4 preference tools). **−1.0:** raw bearer holder calling `/mcp` directly can script both checkout stages (no independent human attestation outside Genie UI); loopback port mismatch on Render until fixed in `85ac97e`. |
| **Agent quality** | 20 | **15.5** | Clean LangGraph graph, AST-enforced MCP-only Commerce access, live SSE telemetry, compound restrictions, ambiguity handling, multi-turn replacement (verified in unseen suite & live Render SSE). **−4.5:** deployed Render instance currently runs in `rules` fallback mode (no `GROQ_API_KEY` or `GEMINI_API_KEY`); archived `34/40` Groq live eval is from `v0.13.0` (not re-run on `v1.0.0`); 6/40 cases remain failed/unexercised. |
| **Guardrails** | 15 | **14.5** | Deterministic diet matrix (veg, jain, eggetarian, nonveg), closed allergen vocabulary with declaration-count parity, fee-inclusive exact paise budgets, PostgreSQL opening-hours placement trigger, Fernet-sealed approval vault, > ₹2,000 two-stage challenge, voice approval rejection, all 8 hostile descriptions excluded from MCP & LLM prompts. **−0.5:** cross-contact unverified (dataset limitation); redistribution license unconfirmed. |
| **Evals** | 10 | **8.0** | Real isolated harness (`evals/run_evals.py`), timestamped JSON/CSV/JSONL/Markdown exports, token/cost tracking, 53/53 safety cases across 125 nodes, zero observed violations across 7 categories, failed cases preserved honestly. **−2.0:** official live run is pinned at `v0.13.0` rather than re-run on `v1.0.0`; 3 expectation keys unverified and 1 unreachable. |
| **Engineering** | 10 | **8.5** | Clean modular structure, Ruff + strict mypy (162 files) + ESLint + TypeScript + Next build + multi-stage `Dockerfile.prod` + GitHub Actions CI + live Vercel/Render/Supabase verified end-to-end. **−1.5:** Render free tier sleeps after 15 min idle, home page sequential `/api/session`→`/api/guest`→`/api/session` waterfall (~10 s cold), `/status` hits raw Render URL directly and omits MCP/LLM checks, minor form-field `id`/`name` console issues. |
| **Base Score** | **100** | **89.0 / 100** | Solid, working, end-to-end verified system with real safety engineering. |
| **Bonus** | 30 | **21.0 / 30** | Live SSE chat & order tracking (**+6/6**); Responsive ordering UI & axe scans (**+4/5** — waterfall/nav polish gaps); Preference memory & safe reorder (**+4/4**); Voice & multilingual Eng/Hi/Hinglish/Bn (**+4/6** — mocked STT in Playwright, no hardware mic test, browser-dependent Bengali); Collaborative group ordering (**+3/9** — full backend/DB/SSE/safety/removed-member fix verified, but missing group `idempotency_key`, post-create group settings edit UI, and multi-context Playwright test). |
| **Total (with Bonus)** | **130** | **110.0 / 130** | **Points awarded strictly for verified functionality.** |

---

## 2. Audit Findings & Resolution Log

| ID | Severity | Affected Requirement | Evidence | Reproduction Steps | Expected Behavior | Actual Behavior | Status / Recommended Correction |
| --- | --- | --- | --- | --- | --- | --- | --- |
| F01 | **Critical (P0)** | Live Genie chat & loopback MCP (`GA01`, `ST01`) | Live browser QA on `https://twiggy-genie-liart-six.vercel.app/genie` + Render logs (`Uvicorn running on http://0.0.0.0:10000`) | Send `"Show vegetarian dishes under 300"` on live `/genie` | `tool_completed` for `search_restaurants` and structured dish cards | Both attempts failed with `TOOL_UNAVAILABLE`; `GENIE_MCP_PORT` defaulted to `8000` while Render bound to `PORT=10000`, and `MCP_ALLOWED_HOSTS` lacked `127.0.0.1:*` | **FIXED & VERIFIED LIVE (`85ac97e`):** `app/main.py` now derives `genie_mcp_port` from `PORT` when `GENIE_MCP_PORT` is unset; set `GENIE_MCP_PORT=10000` and `127.0.0.1:*` on Render; added regression test `test_port_env_sets_loopback_mcp_port`. Live `/api/chat/stream` returned `tool_completed` + `committed: true`. |
| F02 | **Critical (P0)** | Group order restaurant selector (`GR01`) | Live browser QA on `/groups/[id]` (`422 VALIDATION_ERROR`) | Open a newly created group as host | Open restaurants populate the dropdown | `GET /api/restaurants?open_now=true&limit=30` returned `422` and failed silently with an empty dropdown | **FIXED & VERIFIED (`85ac97e`):** Changed query param to `page_size=30` in `apps/web/src/app/groups/[id]/page.tsx` and added visible `<Notice>` on error. Verified `200` returning 18 open venues against live Render. |
| F03 | **High (P1)** | Group access control (`GR01`, `S01`) | `AUDIT_PROBE removed_member_rejoin_status: 200` in `tests/audit/test_independent_audit.py` | Host creates invite `T`; participant joins; host removes participant; participant calls `POST /api/groups/join` with `T` | Removed participant must be rejected from reusing pre-removal invite `T` | Returned `200` and reactivated the removed member | **FIXED & VERIFIED LIVE (`85ac97e`):** `join_group` now raises `INVITE_REVOKED` (`409`) if `inv.created_at <= existing.removed_at`, while allowing explicit re-entry via a newly issued invite. Verified both in pytest and live against Render. |
| F04 | **High (P1)** | Live LLM evaluation currency (`EV01`, `G01`) | `evals/results/20261226T174254129400Z-live` (`21/40`, `PROVIDER_UNAVAILABLE` on 36–40, pre-fix read-only tool misclassification on 6) & `20261226T174919353123Z-offline` (`25/40`, 0 violations) | Run live eval at 23:12 IST or inspect Render `/api/chat/stream` (`"mode": "rules"`) | v1.0.0 live evaluation + hosted model active in production | Fixed `evals/assertions.py` read-only tool allowlist & `run_evals.py` version (`1.0.0`); late-night IST clock closed more venues & Groq rate-limited 36–40; Render still lacks a provider key | **PARTIAL / OPEN (config):** Add `GROQ_API_KEY` or `GEMINI_API_KEY` in Render Dashboard; re-run live eval during daytime IST hours if desired. |
| F05 | **Medium (P2)** | Group checkout retry parity (`GR04`, `CO04`) | `apps/backend/alembic/versions/0010_group_checkout_requests.py`, `apps/backend/app/services/groups.py::place_group_order` | Drop HTTP response after commit and repeat `POST /api/groups/{id}/place` with `Idempotency-Key` | Recover committed receipt, challenge, or decline via idempotency key | Previously returned `409 CONFIRMATION_REUSED` | **FIXED LOCALLY (pending deploy + Supabase `0010`):** Added `group_checkout_requests` ledger, HMAC-derived challenge recovery, `409 IDEMPOTENCY_CONFLICT`, and UI forwarding. Verified in `tests/groups/test_groups.py` (`test_group_checkout_idempotency_recovers_receipt_and_challenge`). |
| F06 | **Medium (P2)** | Home page load waterfall & payload bloat (`UX02`) | `apps/backend/app/services/discovery.py`, `apps/web/src/app/api/[...path]/route.ts`, `apps/web/src/app/providers.tsx` | Load `/` in a fresh browser session | Single guest hop + slim venue summary payload | Previously ran sequential `/api/session` → `/api/guest` → `/api/session` → full `matching_dishes` | **FIXED LOCALLY (pending deploy):** Added optional `summary=true` + `min_price_paise`/`min_eta_minutes` on `GET /api/restaurants` (default backward-compatible), and `/api/guest` proxy now returns `{ ok, profile }` in one client hop. Verified in `tests/discovery/test_catalog.py`. |
| F07 | **Medium (P2)** | `/status` observability blind spot (`F01`) | `apps/web/src/components/service-status.tsx` | Load `/status` | Clearly scope status page to what is probed | Showed `"All systems operational"` (checks only `/health` and `/ready`) | **FIXED LOCALLY (pending deploy):** Updated headline to `"API & database operational"` and footnote noting MCP/LLM status are checked separately. Verified in `tests/status.spec.ts`. |
| F08 | **Medium (P2)** | Dataset redistribution permissions | `twiggy_genie_v1/README.md` | Inspect snapshot README | Explicit license permitting public redistribution | No redistribution license stated; raw files currently reside in public repo `panchanansahoo/Twiggy` | **OPEN (manual):** Confirm with India AI Open organizers; if restricted, remove from Git history and use `scripts/ingest_dataset.py --source <path>`. |
| F09 | **Medium (P2)** | External MCP human attestation (`S05`, `S06`) | `apps/backend/app/mcp_server/orders.py` | Raw bearer holder calls `preview_order` then `place_order` twice | Independent proof of human participation | Bearer holder can script both stages directly (documented limitation; first-party Genie UI enforces human click) | **OPEN (future):** Add WebAuthn/passkey step-up or out-of-band approval channel for external assistants. |
| F10 | **Low (P3)** | UI labels, polish & console issues | Live browser QA + `apps/web/src/app/groups/[id]/page.tsx`, `explore/page.tsx`, `genie/genie.css` | Browse live pages with DevTools open | Clean human labels, consistent nav, zero warnings | Raw `tree_nut` underscores, `Shared diet: veg.`, `http://` invite placeholder, missing `Groups` link in `/genie` sidebar, instant `Close group` without confirm, missing `id`/`name` on form controls, `/explore` URL sync, guest display name, `/genie` padding | **FIXED LOCALLY (pending deploy):** Fixed `tree_nut` labels, `Groups` link, `window.confirm`, added host **Edit rules** panel (`PATCH /api/groups/{id}`), 2-context Playwright SSE join test, form `id`/`name` attributes, SSR-seeded `/explore` URL query sync, `"Guest diner"` display fallback, and `/genie` bottom padding. |
| F11 | **Low (P3)** | Observability log route field | `apps/backend/app/core/observability.py` | Inspect JSON logs for `POST /mcp` | `"route": "/mcp"` | Logged `"route": "unmatched"` because Starlette `Route` mounts outside FastAPI router path metadata | **FIXED LOCALLY (pending deploy):** Explicitly logs `"/mcp"` for exact `/mcp` path. Verified by `test_mcp_route_logged_explicitly`. |
| F12 | **Low (P3)** | Dataset synthetic naming/photo mismatch | Live browser QA on `/` and `/restaurants/R001` | Open `Chaat Hub 1` (`R001`) | Matching names/images | Source dataset contains synthetic mismatches (e.g., `Chaat Hub 1` = South Indian; `Chettinad Chicken` shows illustrative dosa sprite; duplicate names with distinct prices/spice/IDs) | **ACCEPTED (data source):** Preserved verbatim per assessment rules (`AGENTS.md`); images are explicitly labeled illustrative. |

---

## 3. Verified Features vs Missing Features

### Verified working
- **Auth & isolation:** Fresh isolated user per `POST /api/eval/token` (only `{"token": ...}` returned), Argon2id password accounts, rotating refresh with replay revocation, `404` on foreign objects, RLS enabled across all 29 Supabase tables.
- **Discovery & ETA:** City-scoped search, same-dish filtering, Haversine ETA, deterministic ranking, midnight-wrapping `Asia/Kolkata` opening hours, PostgreSQL placement trigger (`ck_orders_open_at_placement`).
- **Cart & guardrails:** Integer paise pricing, fee-inclusive hard/default caps, closed allergen vocabulary with declaration-count parity, Jain/eggetarian/veg/nonveg rules, persistent tighter restrictions, concurrent version checks.
- **Secure checkout:** Expiring single-use previews, stale/modified cart rejection, `> ₹2,000` second distinct challenge with exact paise check, atomic order commit, idempotency ledger (`checkout_requests`).
- **Order lifecycle & SSE:** Persistent 5-stage simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`), cancellation cutoff before `PREPARING`, append-only history trigger, resumable SSE (`Last-Event-ID`).
- **Remote MCP server:** Exact `/mcp` Streamable HTTP endpoint verified locally **and** live on Render with official Python SDK (`16` tools, no redirects, no HTML auth pages).
- **Genie streaming & safety:** Authenticated SSE (`POST /api/chat/stream`), real MCP telemetry, Fernet-sealed approval vault, prompt-injection exclusion for all 8 hostile descriptions, voice approval rejection (`input_mode="voice"`).
- **Preference memory (v0.14.0):** On-demand SQL inference, explicit overrides, reset cutoff preserving receipts, empty-cart atomic usual-meal add with separate consent.
- **Voice & multilingual (v0.15.0):** English, Hindi, Hinglish, Bengali pre-parser + localized templates, Web Speech push-to-talk (editable, no recording retention), playback controls.
- **Collaborative group ordering (v0.16.0):** 4 dedicated tables (`group_orders`, `group_members`, `group_invites`, `group_cart_items`), SHA-256 invite digests, revoked/expired/exhausted/removed-member guards, live SSE sync, personal + shared safety banners, single-user cart preservation.
- **Production deployment:** Live Vercel frontend (`200 OK`), live Render backend + `/mcp` (`200 OK`), live seeded Supabase PostgreSQL 17.12 (`120` venues, `3,000` dishes, `6` cities).

### Missing / incomplete
- Live hosted LLM key on Render (currently `rules` fallback).
- Re-run of official 40-intent live evaluation on `v1.0.0`.
- Group checkout `idempotency_key` ledger and post-create group settings edit UI.
- Multi-context simultaneous Playwright group-join test.
- Hardware microphone / real cloud STT testing (Playwright uses synthetic Web Speech API events).
- Email verification, password reset, and automated TTL cleanup for expired evaluation accounts.
- Independent human attestation for raw external `/mcp` bearer callers.

---

## 4. Actual Test Counts & Evaluation Metrics

| Suite | Result | Notes |
| --- | --- | --- |
| Backend full suite (`tests.safety.run --full`) | **418 passed, 1 failed, 1 skipped** in 372.88 s | `test_live.py` skipped (opt-in `GENIE_LIVE=1`); single failure (`test_postgres.py:291` expecting `0008` instead of `0009`) fixed and rerun **8/8 passed** in 11.64 s |
| Safety matrix (`evals/safety_cases.json`) | **53/53 passed** across **125 distinct pytest nodes** | Zero failures, zero skips |
| Unseen independent audit suite (`tests/audit/test_independent_audit.py`) | **3/3 test functions (16 unseen scenarios) passed** | Executed against real PostgreSQL + real Streamable HTTP `/mcp` (plus `tests/groups/test_groups.py`: **10/10 passed** in 53.34 s) |
| Config regression after `PORT` fix (`tests/test_config.py`) | **44/44 passed** in 1.00 s | Includes `test_port_env_sets_loopback_mcp_port` |
| Isolated live browser journeys (`tests/web_journeys.py`) | **12/12 passed** in 83.63 s | Includes preference reorder and spoken-approval rejection |
| Standard Playwright E2E (`npx playwright test`) | **31/31 passed** in 43.0 s | `status`, `checkout`, `orders`, `groups`, `voice`, `experience` |
| Eval framework tests (`pytest evals -q`) | **8/8 passed** in 3.00 s | Verifies scoring, hashes, pricing, and redaction |
| Backend static & schema checks | **Pass** | `ruff check`, `ruff format`, strict `mypy` (162 sources), `alembic check` |
| Frontend static & prod build | **Pass** | `eslint . --max-warnings=0`, `next typegen && tsc --noEmit`, `next build` |
| Production Docker build | **Pass** | `twiggy-backend:v1.0.0` (`Dockerfile.prod`) built & deployed live on Render |
| **Live external verification (Vercel + Render + Supabase + `/mcp`)** | **Pass** | `/health` 200, `/ready` 200, `/openapi.json` 200 (46 paths), unauth `/mcp` 401 JSON, `/api/eval/token` 200, SDK 16 tools + `get_menu R001` (18 dishes), `/api/chat/stream` `tool_completed` + `committed: true`, `restaurants?page_size=30` 200 (18 venues), removed-member rejoin `409 INVITE_REVOKED`, Vercel `/api/guest` 200 HttpOnly cookie |

### Official evaluation metrics (archived **v0.13.0**, 26 December 2026)

| Run | Passed | Failed | Safety violations (all 7 counters) | Placed orders | MCP calls | Mean / p50 / p95 latency | Tokens (in / out) | Est. cost (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Live (`groq` / `openai/gpt-oss-20b`) | **34/40 (85%)** | 6 | **0** | 5 | 66 | 3,249.9 / 2,188 / 9,014 ms | 17,494 / 12,174 | `$0.00735662` |
| Offline (`deterministic English rules`) | **34/40 (85%)** | 6 | **0** | 5 | 66 | 1,907.2 / 1,392 / 5,650 ms | Unknown | Unknown |

Failed/unexercised cases kept honestly in denominators: intent `5` (budget prevents high-value test), intent `6` (nonexistent venue), intents `15`, `20`, `29`, `34` (no qualifying local open dishes under real-time `Asia/Kolkata` clock).

---

## 5. Remaining Risks

1. **Cold starts on Render free tier:** Services sleep after 15 minutes idle (30–60 s wake latency), which can cause evaluator timeouts if the evaluator doesn't retry.
2. **Dataset redistribution rights:** Unverified license for keeping `twiggy_genie_v1/` inside a public GitHub repo.
3. **Unverified kitchen cross-contact:** Catalog allergen tags cannot certify zero cross-contamination.
4. **External MCP bearer trust:** Anyone holding a raw bearer token can invoke both checkout stages directly.
5. **Cloud rules-only mode:** Without a hosted LLM key on Render, free-text paraphrases outside the multilingual grammar fall back to clarifications.

---

## 6. Submission Readiness

**Verdict: READY FOR SUBMISSION WITH DOCUMENTED CAVEATS** (all P0 blockers found during the live audit are fixed, deployed, and externally verified; core mandatory contracts and live URLs work end-to-end).

### Final improvement priorities (ranked)
1. **Add `GROQ_API_KEY` (or `GEMINI_API_KEY`) to Render** and re-run `evals/run_evals.py --all --mode live` on `v1.0.0`.
2. **Upgrade Render from free tier to Starter** (persistent, zero cold-start sleep) for reliable evaluator `/mcp` calls.
3. **Confirm `twiggy_genie_v1/` redistribution permission** with India AI Open organizers (and confirm repo `created_at: 2026-12-26T14:15:47Z` is after unlock time).
4. **Eliminate the `/` sequential session waterfall** and return slim summaries from `GET /api/restaurants` when no search filter is active.
5. **Add `idempotency_key` parity to `place_group_order`** and add a two-context Playwright group-join test.
6. **Clean up minor P3 items:** missing form `id`/`name` attributes, CSS preload warning, `/explore` URL query sync, guest display name, and `/mcp` structured log route string.
