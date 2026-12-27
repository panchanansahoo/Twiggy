# Project progress

## Live evaluation recovery · 27 December 2026

- Traced failures 8 and 35 to provider connection establishment. Added one bounded retry before transmission and retained the original model deadline. No chat POST, Commerce operation or partially received response is replayed.
- For unavailable queries, Genie asks before broadening the search and retains safety constraints. A “yes” to alternatives can only search. Two PostgreSQL regressions cover preserved exclusions and stale checkout decisions.
- The independent [feasibility audit](evals/feasibility.py) found six blockers even with all menus considered. Case 5 has a ₹400 cap, case 6 names an absent venue, 15/29 lack local chicken biryani and 20/34 lack a local Desserts venue. All 40 cases, scores and original failures remain intact.
- The existing Groq account had insufficient remaining GPT-OSS requests for a full rerun. A process-local Qwen override passed live tool discovery. The production model configuration is unchanged. Twelve framework checks, Ruff and strict typing passed.
- Clean `1978817` runs archived: [live `qwen/qwen3.8-27b`](evals/results/20261227T050208392587Z-live/REPORT.md) (found untracked in the workspace from 10:32 IST) scored **34/40 (85.0%)** with 50/50 provider calls succeeding, 0 violations, 0 fallbacks, 0 rate limits, 0 connection retries needed, 5 placed orders, 66 MCP calls, and both intents 8 and 35 passing (`27,671` in / `2,338` out tokens; `$0.0314888` USD list-price estimate, actual charge depends on account tier/quota). [Offline rules](evals/results/20261227T050931418637Z-offline/REPORT.md) also scored **34/40 (85.0%)** with identical pass/fail (`5, 6, 15, 20, 29, 34`), 0 violations, 5 placed orders, and 66 MCP calls. Verification in this session passed `evals` (`12/12`), `tests/agent/test_provider.py` + `tests/agent/test_chat.py` (`28/28`), and `evals.feasibility` (`34/40` upper bound) with zero external API calls.
- Added `openrouter` (`OPENROUTER_API_KEY`, default `openrouter/free`) and keyless loopback-validated `ollama` (`OLLAMA_BASE_URL`, default `http://127.0.0.1:11434/v1` / `qwen3:4b-instruct-2507-q4_K_M`) in [config.py](apps/backend/app/core/config.py) and [provider.py](apps/backend/app/agent/provider.py), allowed `:` in `GENIE_MODEL` (for `:free` and `:tag` IDs), skipped `Authorization` when keyless, allowed keyless `ollama` in [run_evals.py](evals/run_evals.py), and updated [.env.example](.env.example), [GENIE.md](docs/GENIE.md), and [README.md](README.md).
- Diagnosed Gemini free-tier models against the configured key: `gemini-helium` and `gemini-3.8-flash` timed out at 20 s, `gemini-2.5-flash-lite` returned HTTP 404 (recommending `models/gemini-3.5-flash-lite`), and `gemini-3.5-flash-lite` succeeded in 2,552 ms (`321` in / `30` out tokens). Updated the Gemini default to `gemini-3.5-flash-lite`. Verified `tests/agent/test_live.py` with `GENIE_PROVIDER=gemini` (**1 passed**, 6.64 s), `GENIE_PROVIDER=openrouter` (**1 passed**, 8.52 s, `openrouter/free`), local Ollama `qwen3:4b-instruct-2507-q4_K_M` (`11,909` ms cold / `2,710` ms warm, `422` in / `43` out tokens), Ruff check & format (230 files), strict mypy (168 sources), `tests/agent/test_provider.py` (**13/13**), `tests/test_config.py` (**53/53**), and `evals` (**12/12**).
- Full 40-case [live Gemini `gemini-3.5-flash-lite` run](evals/results/20261227T053048212020Z-live/REPORT.md) (`1978817` with local provider edits, `--delay 9`) scored **31/40 (77.5%)**, **0** violations across all seven counters, **5** placed orders, **66** MCP calls, **0** rate limits, **0** connection retries, mean/p50/p95 `4,358 / 2,932 / 13,008` ms, and `14,003 / 1,259` observed tokens (cost unknown). The four non-structural misses (`2, 12, 20, 31`) were upstream HTTP `503` responses (intentionally not retried after send); `5, 6, 15, 20, 29, 34` remain the six structural catalog/rubric blockers.
- Local Ollama (`qwen3:4b-instruct-2507-q4_K_M`, offline, \$0) exposed two general issues in the initial [19/40 run](evals/results/20261227T054537293964Z-live/REPORT.md): small local models ignored `tool_choice="required"` on short action turns (`KeyError: 'tool_calls'`), and [planner.py](apps/backend/app/agent/planner.py) accepted allergen-free phrases (e.g. `"gluten free"`) as `preferred_cuisine` (breaking `9, 16, 23, 30, 37`). Fixed both by using `response_format` `json_schema` for Ollama in [provider.py](apps/backend/app/agent/provider.py) and rejecting `(?:{TAGS})[ -]free` cuisines in [planner.py](apps/backend/app/agent/planner.py). After the fixes (Ruff, formatting 234 files, strict mypy 168 sources, `test_provider.py` + `test_search_language.py` **39/39** passed), the [Ollama rerun](evals/results/20261227T054938493033Z-live/REPORT.md) scored **34/40 (85.0%)** with **50/50** calls succeeding, **0** violations, **0** fallbacks, **5** placed orders, **66** MCP calls, mean/p50/p95 `2,531 / 1,960 / 6,377` ms, and `6,276 / 871` tokens (`71 pass / 3 unverified / 1 unreachable / 0 fail`).
- Added two runtime optimizations without changing safety or Commerce enforcement: `planner.is_direct_command()` bypasses wasted LLM calls on unambiguous pure commands (`Add 2 D2899`, `Checkout`, `Clear my cart`, `Cancel order`, and milder-swap picks) in [planner.py](apps/backend/app/agent/planner.py) and [graph.py](apps/backend/app/agent/graph.py), and [ToolModel](apps/backend/app/agent/provider.py) reuses a per-event-loop keep-alive `httpx.AsyncClient` closed on shutdown in [main.py](apps/backend/app/main.py) and [runner.py](evals/runner.py). Verification passed Ruff, formatting (236 files), strict mypy (168 sources), the full agent suite (**158 passed, 1 deselected**), and `evals` (**12/12**). The [optimized Ollama benchmark](evals/results/20261227T061910602764Z-live/REPORT.md) scored **34/40** with **0** violations and **0** errors while cutting model calls **50 → 40 (−20%)**, input tokens **6,276 → 5,041 (−19.7%)**, output tokens **871 → 709 (−18.6%)**, mean latency **2,531 → 2,273 ms (−10.2%)**, and p95 latency **6,377 → 4,208 ms (−34.0%)**.

- **Pass 8 — MCP transport order, schema trim & external tool telemetry (27 December 2026):** Moved query-param and duplicate-`Host` `400` checks before DB auth in [transport.py](apps/backend/app/mcp_server/transport.py) (avoiding DB RTTs on malformed requests); stripped redundant Pydantic `"title"` keys from all 16 MCP tool `inputSchema`/`outputSchema` definitions via `_strip_titles()` in [tools.py](apps/backend/app/mcp_server/tools.py) (`tools/list` **68,633 → 54,926 bytes, −20.0%**); emitted sanitized `mcp.tool_completed` JSON logs (`tool_name`, `outcome_code`, `duration_ms`; `"unknown"` for unrecognized names) in [tools.py](apps/backend/app/mcp_server/tools.py) and allowlisted those fields in [observability.py](apps/backend/app/core/observability.py); and added protocol assertions in [test_protocol.py](apps/backend/tests/mcp/test_protocol.py). **Verification:** Ruff check/format (179 files), strict `mypy` (168 sources), `tests/mcp/test_protocol.py` (**7/7**, 16.17 s), `test_chat.py` + `test_catalog_safety.py` + `test_adversarial.py` + `test_preferences.py` (**50/50**, 160.74 s, `-W error::sqlalchemy.exc.SAWarning`), Playwright E2E (**36/36**, 26.5 s, incl. `sanitize.spec.ts`), and `tests/web_journeys.py` (**13/13**, 78.92 s, confirming sanitized `mcp.tool_completed` logs at `52–55 ms` on denied `add_to_cart` calls).
- **Pass 7 — AI failover, streaming bounds, schema trim, display sanitization & shared vectors (27 December 2026):** Added opt-in `GENIE_FALLBACK_PROVIDERS` (`[]` default) in [config.py](apps/backend/app/core/config.py) and [.env.example](.env.example); added `FallbackProvider` + per-provider `_CircuitBreaker` (`3` consecutive `429`/5xx/connect/timeout errors → `30 s` cooldown, splitting remaining deadline so a hung primary leaves room for fallback) and `Prediction.provider` reporting in [provider.py](apps/backend/app/agent/provider.py), [graph.py](apps/backend/app/agent/graph.py), and shutdown cleanup in [main.py](apps/backend/app/main.py); added `provider`/`circuit_open` to `JsonFormatter` in [observability.py](apps/backend/app/core/observability.py); switched `ToolModel` to `client.stream("POST", ...)` with `content-type` (`application/json`/`+json`) validation, `content-length` pre-check, and incremental `64 KiB` byte cap before buffering; stripped redundant Pydantic `"title"` keys from `_PROPOSAL_SCHEMA` (`577 → 479` bytes, **−17.0%**); added `clean_display()` in [streaming.py](apps/backend/app/agent/streaming.py) stripping control, newline, and bidi override chars (preserving Indic ZWNJ/ZWJ) across [streaming.py](apps/backend/app/agent/streaming.py), [localized.py](apps/backend/app/agent/localized.py), and [personalization.py](apps/backend/app/agent/personalization.py); precompiled `planner.py` direct/command regexes ([planner.py](apps/backend/app/agent/planner.py)); extracted [sanitize.ts](apps/web/src/lib/sanitize.ts) for [genie/page.tsx](apps/web/src/app/genie/page.tsx); and tied both [test_safety.py](apps/backend/tests/agent/test_safety.py) and [sanitize.spec.ts](apps/web/tests/sanitize.spec.ts) to shared [evals/sanitizer_vectors.json](evals/sanitizer_vectors.json) (18 vectors). Migrated [test_provider.py](apps/backend/tests/agent/test_provider.py) to mock `AsyncClient.stream` and added tests for schema stripping, chunked oversize abort, non-JSON rejection, failover, circuit breaker, and `clean_display()`. **Verification:** Ruff check/format (179 files), strict `mypy` (168 sources), `evals` (**12/12**), backend AI/config unit tests (**173/173**, `-W error::sqlalchemy.exc.SAWarning`), web ESLint (`--max-warnings=0`), `next typegen`, `tsc --noEmit`, `next build` (19/19 routes), and Node shared-vector check (**18/18**).
- **Pass 6 — AI optimization, latency & security hardening (27 December 2026):** Added lazy turn-scoped MCP `ClientSession` reuse inside a single owner task in [mcp_client.py](apps/backend/app/agent/mcp_client.py) (entered per turn in [chat.py](apps/backend/app/api/chat.py); standalone one-shot calls still work and broken sessions recover on retry); switched [transport.py](apps/backend/app/mcp_server/transport.py) auth, the four lock-free read-only MCP tools (`search_restaurants`, `get_menu`, `view_cart`, `get_order_history`) in [tools.py](apps/backend/app/mcp_server/tools.py), and `GET /api/conversations{,/{id}}` in [chat.py](apps/backend/app/api/chat.py) to `autocommit_sessions`; projected minimal columns in `recent()`/`history()` (no checkpoint JSONB or `sealed_approval` ciphertext downloaded) and folded `max(sequence)` into `save()`'s `FOR UPDATE OF conversations` query in [conversations.py](apps/backend/app/repositories/conversations.py); skipped redundant `get_menu` in `actions.checked_cart()` ([actions.py](apps/backend/app/agent/actions.py)) when the cart already enforces temporary diet/allergen limits with declared allergens; expanded `planner.is_direct_command()` (preserving existing `make it two` bypass contract) and added `planner.is_blocked_instruction()` ([planner.py](apps/backend/app/agent/planner.py), [graph.py](apps/backend/app/agent/graph.py)) so pure commands and deterministic refusal phrases skip wasted LLM calls; hardened [provider.py](apps/backend/app/agent/provider.py) (cached schema/tool payloads, `follow_redirects=False`, 20-conn / 60 s keep-alive pool with `pool` timeout, `max_completion_tokens=512` + `reasoning_effort="low"` on Groq GPT-OSS / `max_tokens=512` elsewhere, `64 KiB` response / `2,048` char argument caps, strict `int` usage checks); hardened credential/control/bidi sanitization identically in [memory.py](apps/backend/app/agent/memory.py) and [genie/page.tsx](apps/web/src/app/genie/page.tsx) (NFKC + zero-width detection, Gemini `AIza...`, `sk-...`, `gsk_...`, `eyJ...`, `Basic`, `Authorization:`, `x-api-key:`, `cookie:`, `postgres(ql)://user:pass@`); and added sanitized `error_type`/`status` logs on provider and turn failures ([graph.py](apps/backend/app/agent/graph.py), [api/chat.py](apps/backend/app/api/chat.py), [events/chat.py](apps/backend/app/events/chat.py)). **Localhost + PostgreSQL benchmark (5 warm runs, fixture model):** `checkout_preview` `1,220.9 → 513.0 ms` (**−58.0%, 2.38×**, `3 → 2` tools), `place_order` `441.4 → 436.8 ms` (1-tool turn still pays MCP init), `GET /api/conversations` `36.1 → 32.7 ms`, `GET /api/conversations/{id}` `36.9 → 34.1 ms`, and reused MCP call `324.9` ms (1st incl. init) vs `74.2 ms` (2nd). **Verification:** Ruff check/format (179 files), strict `mypy` (168 sources), ReDoS 1,500-char timing (< 23 ms worst case), `evals` (**12/12**), web ESLint (`--max-warnings=0`), `next typegen`, `tsc --noEmit`, `next build` (19/19 routes), full `tests/agent` + `tests/mcp/test_protocol.py` + `tests/test_config.py` with `-W error::sqlalchemy.exc.SAWarning` (**226/227** first run; fixed `make it two` contract conflict in `planner.py` + `test_safety.py`, rerun of `test_search_language.py` + `test_safety.py` **64/64** passed; 1 opt-in live test deselected).
- **Pass 5 — discovery CPU/ORM elimination, AVIF sprites & Vercel telemetry (`62e9370`, 27 December 2026):** Rewrote `read_catalog()` ([repositories/discovery.py](apps/backend/app/repositories/discovery.py)) to project explicit columns into slotted `CatalogRestaurant`/`CatalogDish`/`CatalogItem`/`CatalogVenue` dataclasses (skipping SQLAlchemy ORM hydration of 20 restaurants + 500 dishes and unused columns while keeping the materialized `city_venues` CTE and PK-indexed `ARRAY(...)` allergen subquery intact; `ItemLike`/`VenueLike` unions preserve `Item`/`Venue` compatibility in cart/groups/usual/tests and [policies.py](apps/backend/app/guardrails/policies.py)); deferred `DishView` construction in `Discovery.restaurants()` ([services/discovery.py](apps/backend/app/services/discovery.py)) until after paging and skipped it entirely when `summary=True`, ranking directly via `_rank_candidates` (preserving exact `-max_price_paise` for `price_desc`, `min_eta_minutes` for `eta_asc`, and tie-breaks); added a canonical lowercase `ALLERGENS` fast path in [preferences.py](apps/backend/app/core/preferences.py) (equivalent validation, zero regex work on canonical codes); encoded `cuisines.avif` (`960×480`, alpha preserved, `139.8 → 84.1 KB`, **−39.8%**) and `meals.avif` (`1280×853`, `230.6 → 159.1 KB`, **−31.0%**) with CSS `image-set(...)` WebP fallbacks in [experience.css](apps/web/src/app/experience.css); and mounted `@vercel/analytics` (`2.0.1`) + `@vercel/speed-insights` (`2.1.1`) in [layout.tsx](apps/web/src/app/layout.tsx). **Local profiler (25 runs):** `read_catalog` `28.10 → 6.34 ms` (**4.4×**), `restaurants(summary=True, page_size=8)` `54.55 → 9.97 ms` (**5.5×**), `restaurants(summary=False, page_size=8)` `48.99 → 10.60 ms` (**4.6×**), `restaurants(summary=False, page_size=20)` `53.56 → 12.52 ms` (**4.3×**), `restaurants(max_price=1)` `57.95 → 13.25 ms` (**4.4×**), and 10× `cProfile` calls `454,442 → 118,230` (**−74.0%**, `0.951 → 0.141 s`, **6.7×**; `food_policy` `209 → 18 ms`, `check_allergens` `96 → 12 ms`). **Live Render Free (`dep-dcodkamc6qcc73fskdg0`, 5 warm keep-alive runs; paired `/ready` floor `203.5 ms` vs `105 ms` prior):** `restaurants(summary=True, page_size=8)` `390 → 202.0 ms` (min `198.3 ms`, **~0 ms above `/ready` vs +285 ms prior**; second 7-run pass `205.4 ms` / min `161.3 ms` vs `trust/summary` `188.2 ms`), `restaurants(summary=False, page_size=8)` `378 → 219.0 ms` (min `191.2 ms`; noisy 7-run pass `307.0 ms` / min `188.2 ms`), `restaurants(summary=False, page_size=20)` `199.3 ms` (`207.1 ms` 7-run pass, `163 KB` raw gzipped), `restaurants(summary=True, sort=price_desc)` `199.7 ms`, **6/6 live sort parity** (`summary=True` vs `summary=False`), and Vercel `bom1::sin1` `/api/trust/summary` `245.5 ms` (min `184.7 ms`). Live Vercel (`dpl_Co8VppNowNtpQF5iiMAt7MqRs6UT`) serves `/cuisines.avif` (`86,122 B`, `image/avif`), `/meals.avif` (`162,969 B`, `image/avif`), `image-set(...)` CSS, and `200` on `/_vercel/insights/script.js` and `/_vercel/speed-insights/script.js` (both mounted in immutable chunks). **Verification:** Ruff format/check, strict `mypy` (168 files), **122/122** backend tests (`-W error::sqlalchemy.exc.SAWarning`) plus cross-sort `summary_mode` parity test, web ESLint (`--max-warnings=0`)/typecheck/`next build` (19/19 routes, `/` static), **35/35** Playwright E2E (26.4 s), and live `scripts/verify_deployment.py --city Mumbai --simulate-checkout` (1 probe, **16** typed MCP tools, order placed and cancelled).
- **Full-stack performance optimizations (27 December 2026):** Compressed `apps/web/public/*.webp` (1,787.0 KB → 522.0 KB, −70.8%, alpha preserved on `cuisines.webp`); replaced the CSS hero background with Next.js 16 `<Image fill preload fetchPriority="high" />` and AVIF/WebP formats in [discovery.tsx](apps/web/src/components/discovery.tsx), [experience.css](apps/web/src/app/experience.css), and [next.config.ts](apps/web/next.config.ts) (emitting `<link rel="preload" as="image" fetchPriority="high">` in static `/`); removed per-card ref-callback `setState` and O(n²) cuisine counting in `discovery.tsx`; aligned Vercel Function region from `iad1` to `sin1` in [vercel.json](apps/web/vercel.json); eliminated redundant DB round-trips and N+1 lookups (`GET /api/cart` 12 locked queries → 4 lock-free queries while keeping write/preview locks intact; `GET /api/trust/summary` 5 → 2 queries + mtime-cached safety manifest; `search_customer` 2 → 1 query; `groups.py` `_load_customers` N → 1 query); rewrote `read_catalog` with a materialized `city_venues` CTE and PK-indexed `ARRAY(...)` allergen subquery (Supabase `EXPLAIN ANALYZE` 10.243 ms → 3.863 ms, −62.3%); trimmed `_filter`/`_safe_relaxations` allocations; and added streaming-safe `GZipMiddleware` inside `limit_requests` (`minimum_size=1024`, `compresslevel=5`, excluding SSE/NDJSON) in [main.py](apps/backend/app/main.py) (`restaurants?summary=false` 65,385 B → 4,930 B, −92.5%; `menu` 8,059 B → 944 B, −88.3%; `restaurants?summary=true` 2,984 B → 690 B, −76.9%). Verified: Ruff, strict `mypy` (168 files), web ESLint/typecheck/build, **156/156** affected backend tests, and **35/35** Playwright E2E tests.

- **Supabase Singapore cutover (`hueokkbnulnkwyqqtruw`, `ap-southeast-1`, 27 December 2026):** Created and hardened `twiggy-genie-sg` (PostgreSQL `17.12`, Alembic `0001`–`0011`, **31/31 RLS enabled**, `anon`/`authenticated` revoked, 5 functions pinned to `search_path = public, extensions`, **0 WARN / 0 ERROR** security advisors), seeded `twiggy_genie_v1/` (**6 cities, 8 cuisines, 4 diets, 7 allergens, 120 venues, 3,000 dishes, 3,133 dish_allergens, 4 source_files**), enabled Vercel Web Analytics (`webAnalytics.enabledAt` set), set `DB_POOL_RECYCLE_SECONDS=300` on Render, and redeployed `dep-dcod1bnlk1mc73eh7en0` (`e5af481`). Live Render keep-alive medians (5 warm runs, Singapore Render ↔ Singapore Supabase): `/ready` **105 ms** (from **579 ms**, **5.5×**), `/api/trust/summary` **120 ms** (from **1,111 ms**, **9.3×**), `/api/orders` **121 ms** (from **1,229 ms**, **10.2×**), `/api/groups` **130 ms** (from **1,127 ms**, **8.7×**), `/api/cart` **255 ms** (min **118 ms**, from **1,127 ms**, **4.4×**), `/api/restaurants?summary=true` **390 ms** (min **297 ms**, from **1,685 ms**, **4.3×**), `/api/restaurants?summary=false` **378 ms** (from **1,637 ms**, **4.3×**), and Vercel `bom1::sin1` `/api/trust/summary` **208 ms** (min **173 ms**). Verified `scripts/verify_deployment.py --city Mumbai --simulate-checkout` (**16** typed MCP tools, live writes confirmed in `hueokkbnulnkwyqqtruw`: `users: 2`, `orders: 1`, `rate_windows: 4`).
- **Pass 3 & 4 deployed DB RTT optimizations (`f8b273e` → `d6d9558` → `e5af481`, 27 December 2026):** Set `db_pool_pre_ping=False` (configurable via `DB_POOL_PRE_PING`; `DB_POOL_RECYCLE_SECONDS=300` in [render.yaml](render.yaml)), added shared-pool `Database.autocommit_sessions` (tracking `sessions.kw["bind"]`) in [session.py](apps/backend/app/db/session.py), and switched single-statement/read-only paths (`/ready`, `limit_requests`, `/api/trust/summary`, `GET /api/cart`, discovery, `GET /api/groups`, `GET /api/groups/{id}`, `GET /api/orders`, and SSE poll loops) to autocommit sessions (mutations and `FOR UPDATE` locks unchanged). Live Render keep-alive medians (5 warm runs, Singapore Render ↔ Mumbai Supabase): `/ready` **579 → 239 ms** (min **176 ms**, −58.7%), `/api/trust/summary` **1,111 → 263 ms** (**4.2× faster**, −76.3%), `/api/orders` **1,229 → 331 ms** (**3.7×**), `/api/cart` **1,127 → 409 ms** (min **305 ms**, **2.8×**), `/api/groups` **1,127 → 408 ms** (min **341 ms**, **2.8×**), `/api/restaurants?summary=true` **1,685 → 723 ms** (**2.3×**), `/api/restaurants?summary=false` **1,637 → 705 ms** (**2.3×**), and Vercel `bom1::sin1` `/api/trust/summary` **302 ms** (min **289 ms**; `/health` control **112 → 117 ms**). Verified: Ruff, strict `mypy` (168 files), **119/119** (`d6d9558`) and **107/107** (`e5af481`) backend tests with `-W error::sqlalchemy.exc.SAWarning`, and live `scripts/verify_deployment.py --city Mumbai --simulate-checkout` (**16** typed MCP tools + order placed/cancelled).
- **Pass 2 optimizations (27 December 2026):** Eliminated the 3× N+1 loop in `list_groups()` ([groups.py](apps/backend/app/services/groups.py)) via scalar subqueries and `LEFT OUTER JOIN restaurants` (`GET /api/groups` with 5 populated groups: **13+ → 3 SQL queries**, **23.3 → 12.6 ms median**, −45.9%); collapsed redundant `city_name`, `twiggy_is_open`, and `dish_allergens` queries in `groups.py` `_evaluate()`/`_load_catalog()` (read-only path only; write locks unchanged); merged `list_orders()` count into a window function (**4 → 3 queries**) and reused the joined `CheckoutConfirmation` in `details()` (**−1 query**) in [tracking.py](apps/backend/app/services/tracking.py) (keeping `owned()` lock intact); returned `profile` from `/api/auth/login` and `/api/auth/signup` in [route.ts](apps/web/src/app/api/[...path]/route.ts) and [account.tsx](apps/web/src/components/account.tsx) (eliminating the post-auth `/api/session` waterfall); and converted `.access-image` to lazy-loaded responsive `next/image` (0 bytes on mobile where hidden). Fixed an `SAWarning` cartesian product in `tracking.py` `owned()`. Verified: Ruff, strict `mypy` (168 sources), **62/62** backend tests with `-W error::sqlalchemy.exc.SAWarning`, web ESLint/typecheck/build, and **35/35** Playwright E2E tests (24.6 s).

## Daytime release checks · 27 December 2026 IST

- On the [public deployment](https://twiggy-genie-liart-six.vercel.app/genie), Groq handled the ₹300 spicy vegetarian Hinglish request and the milder follow-up. A peanut-excluding diner selected a ₹148 option. Order history stayed empty until a message-bound approval. A single order appeared, the receipt reflected the exclusions and the test order was cancelled. MCP Inspector CLI 2.20.0 also listed tools, read a cart and searched on Render. Its disposable session was revoked.
- Full [live](evals/results/20261227T043016408271Z-live/REPORT.md) and [offline](evals/results/20261227T043016038949Z-offline/REPORT.md) runs on clean `ccde6d4` scored 32/40 and 34/40. Both verified five placements with no recorded violations. Live cases 8 and 35 had provider connection failures. Both individual reruns passed in [separate archives](evals/results/README.md). Full-run live cost is unknown because the usage records are incomplete.

- [Release CI for ccde6d4](https://github.com/panchanansahoo/Twiggy/actions/runs/52056616929) passed 451 backend tests with one opt-in live test skipped. All 53 safety scenarios passed over 125 distinct nodes. The separate protocol run passed six tests, the framework run passed 11, and Playwright passed 35 web tests and 13 isolated journeys. These counts overlap and are not an official task score.

- Deployed `ccde6d4` to Render Free and Vercel. The web proxy returned 53/53 saved safety cases, one approval at ₹2,000 and two at ₹2,001. All nine hosted Playwright tests passed across groups, the Lab and simulated voice. Physical microphone recognition and playback remain device-dependent.
- Before opening, hosted Groq returned a clarification. After 10:00 IST it returned options. All eight mandatory tools worked in Bengaluru and the synthetic order was cancelled. Two diners in Mumbai shared a cart, saw matching totals and recovered a single receipt after retry. The participant could not lock it. The host cancelled the simulated order.

- All 13 isolated Chrome journeys passed against the production build and a temporary PostgreSQL schema through migration 0011. The scripted model and simulated speech results are separate from provider-backed evaluations.

- Both public services reached `b4fd6c3`. [CI](https://github.com/panchanansahoo/Twiggy/actions/runs/52011389508) passed 451 backend tests with one opt-in skip, 53 safety cases, six SDK checks, nine framework tests, 34 web tests and 13 isolated journeys. The live catalog returned 120 venues and 3,000 dishes across six cities. The first readiness probe failed after idle time, then the API and database recovered. At 09:45 IST no venues were open.
- The production image now includes the safety register. The Lab counts uppercase `PASS` values, labels saved results and discards stale verdicts. Group and incomplete snapshots no longer produce a personal certificate. The SDK rehearsal retries only the readiness GET during startup.
- Verification for these changes passed Ruff, strict mypy, 34 targeted PostgreSQL, policy and SDK tests, 11 framework and readiness tests, ESLint, type checking, the 19-page production build and 35 browser checks. See [15 rehearsal scenarios](docs/EVALUATION_PLAN.md#fifteen-rehearsal-scenarios), the [walkthrough](docs/DEMO_SCRIPT.md) and [interview notes](docs/INTERVIEW_PREPARATION.md).

## Submission rehearsal · 27 December 2026 IST

- **Trust & safety bonus features (no DB migration, 16 MCP tools unchanged):**
  - **Counterfactual safe relaxations:** Added `safe_relaxations` on zero-match `restaurants()` and `menu()` responses ([discovery.py](apps/backend/app/services/discovery.py)) testing only non-safety filters (`open_now` with earliest IST opening time, `max_price` within `+₹50/+₹100/+₹200` capped by profile budget, `max_eta` within `+10/+20/+30 min`, `spice`, `min_rating`)—never relaxing diet, allergens, or profile budget—plus one-click chips in [discovery.tsx](apps/web/src/components/discovery.tsx).
  - **Proof of Safety order certificate:** Added non-secret `safety_certificate` to `GET /api/orders/{order_id}` ([tracking.py](apps/backend/app/services/tracking.py)) sourced from persisted `CheckoutConfirmation` (diet, excluded allergens, fee-inclusive budget check, approval stages, `opening_hours_verified`, `description_excluded`, and 12-char `verification_code` prefix of `terms_digest`), rendered inside [tracker.tsx](apps/web/src/app/orders/tracker.tsx).
  - **Interactive `/trust` Safety Lab:** Added public read-only `GET /api/trust/summary` and `POST /api/trust/evaluate` ([trust.py](apps/backend/app/api/trust.py)) running the real `food_policy()`, `check_budget()`, and integer-paise calculator with prompt-injection description quarantine (zero DB writes), allowlisted proxy access ([route.ts](apps/web/src/app/api/[...path]/route.ts)), footer link ([frame.tsx](apps/web/src/components/frame.tsx)), and 7 one-click trap presets ([trust-lab.tsx](apps/web/src/app/trust/trust-lab.tsx)).
  - **Verification:** Ruff format & lint, strict `mypy` (168 sources), **15/15** (`test_trust_and_relaxations.py` + `tests/mcp/test_protocol.py`), **22/22** (`test_catalog.py` + `test_tracking.py`), web ESLint (`--max-warnings=0`), `tsc --noEmit`, `next build`, Compose rebuild healthy, and Chrome Playwright (**4/4** across `status.spec.ts` + `trust.spec.ts`). Also updated [ARCHITECTURE.md](ARCHITECTURE.md) (`1dfb857`) to reflect `0001`–`0011` and 30 app tables (31 total incl. `alembic_version`).

- **Render synced to `f95566e` & live Groq chat verified:** Triggered Render deploy `dep-dco22k740ujc738j07ng` (commit `f95566e`, matching Vercel `f95566e` and Supabase `0011` with 31 RLS-enabled tables and 0 WARN/ERROR advisors). Prior live deploy `6ebd51a` still defaulted Groq to the removed `llama-3.3-70b-versatile` model (causing silent rules fallback despite `GROQ_API_KEY` being set). After deploying `f95566e`, `scripts/verify_deployment.py https://twiggy-genie-api-eqlf.onrender.com --city Mumbai --simulate-checkout --chat` passed cleanly: **16 typed MCP tools**, **`Chat mode: groq`** (`openai/gpt-oss-120b`, `reply: options`), two-user isolation, and one simulated Mumbai order placed, tracked, and cancelled. Synced [README.md](README.md), [SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md), [KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md), and [DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) to live cloud state.

- **Remaining buildable open items (`0011`):** Added [migration 0011](apps/backend/alembic/versions/0011_account_tokens.py) (`users.email_verified_at` and single-use SHA-256 `account_tokens`), [account_tokens.py](apps/backend/app/services/account_tokens.py), and four auth endpoints (`POST /api/auth/verify-email/{request,confirm}`, `POST /api/auth/password-reset/{request,confirm}`) with anti-enumeration, Argon2id re-hashing, full active-session revocation on reset, rate limits, cleanup pruning, and fail-closed `503` when `EMAIL_WEBHOOK_URL` is unset (no fake email delivery); verified in [test_account_tokens.py](apps/backend/tests/identity/test_account_tokens.py). Added optional `TRAVEL_ROAD_FACTOR` (`1.0` default) and `TRAVEL_BUFFER_MINUTES` (`0` default) across [delivery.py](apps/backend/app/services/delivery.py), REST discovery, MCP catalog, cart quotes, and groups without altering default Haversine ETAs. Added cleanup count keys to `JsonFormatter` in [observability.py](apps/backend/app/core/observability.py).
- **Open-item fixes:** Prevented `milder_options` in [actions.py](apps/backend/app/agent/actions.py) from mutating `m.active_constraints.max_spice` and scoped the `"milder"` spice cap out of `replace` turns in [constraints.py](apps/backend/app/agent/constraints.py); regression tested in [test_chat.py](apps/backend/tests/agent/test_chat.py). Added periodic TTL cleanup in [cleanup.py](apps/backend/app/services/cleanup.py) (wired into [orders.py](apps/backend/app/workers/orders.py) with `EVAL_CLEANUP_*` settings and a capped `60` s startup delay so restarting free-tier hosts still run cleanup) to prune expired rate windows, stale/revoked sessions, and unreferenced evaluation accounts while preserving regular users, orders, confirmations, group state, and `tool_call_logs`; verified in [test_cleanup.py](apps/backend/tests/identity/test_cleanup.py) (1/1 passed). Broad regression run across `tests/identity`, `tests/agent`, `tests/mcp/test_protocol.py`, and `tests/test_config.py` passed **209/209** (after adding `id=uuid4()` in `test_cleanup.py`; 1 opt-in live test skipped). Added Cursor/Claude Desktop connection notes in [MCP_SETUP.md](docs/MCP_SETUP.md) (explicitly marked unverified interactively).
- **Latest `251bdeb` evaluation runs recorded:** Added both clean `251bdeb` runs to [README.md](README.md) and [evals/results/README.md](evals/results/README.md): live Groq `openai/gpt-oss-120b` ([`20261226T184525825936Z-live`](evals/results/20261226T184525825936Z-live/REPORT.md)) **25/40 (62.5%)**, **0** violations, zero 429s, `23,967`/`11,513` tokens, `$0.01608334` est. USD; offline ([`20261226T184721692561Z-offline`](evals/results/20261226T184721692561Z-offline/REPORT.md)) **25/40 (62.5%)**, **0** violations, identical pass/fail.
- Verified the public repository creation date against the 21 December cutoff. Rollback baseline is `6ebd51a`. Retained the existing Vercel and Render Free links. The [MCP guide](docs/MCP_SETUP.md) documents direct token issuance, connection and the new reproducible SDK check.
- On the public API the eight required tools passed in Mumbai with two isolated users, including a simulated placement, tracking and cancellation. Bengaluru returned no open match at this hour. The preceding build reported rules mode on a hosted chat turn.
- Added a two-step milder swap to GA02, preserving quantity, constraints and cart version. Added a slow sign-in notice and corrected the in-app guide. Changed the Groq default to GPT-OSS 120B after verifying tool calling on the available free account. Configured overrides still take precedence.
- New evals record Git revision and dirty state. The older 23:12 live archive actually labels itself 0.15.0. Its original failure evidence is preserved. The 23:20 offline archive labels itself 1.0.0.
- Initial verification included 53/53 safety scenarios, 427 passing backend tests, one HTTP timeout and one opt-in skip. The separate provider run passed four checks including a real model call. Nine evaluation framework tests passed. Web lint, types and production build passed. Follow-up checks appear below when complete.

## v1.0.0 · Production readiness and submission preparation · 26 December 2026

### Post-audit closure (`F05`–`F11`, `evals/` fix)

- **Group checkout idempotency (`F05`):** Added migration [0010_group_checkout_requests.py](apps/backend/alembic/versions/0010_group_checkout_requests.py), `GroupCheckoutRequest` model, optional `Idempotency-Key` header on `POST /api/groups/{group_id}/place`, HMAC-derived challenge recovery, receipt/decline recovery, conflict rejection (`409 IDEMPOTENCY_CONFLICT`), and frontend key forwarding. No raw keys or secrets stored.
- **Browse payload & session waterfall (`F06`):** Added optional `summary=true` and `min_price_paise` / `min_eta_minutes` fields on `GET /api/restaurants` (backward compatible; default `summary=false` preserves `matching_dishes`). The Next.js `/api/guest` proxy now fetches `/api/profile` server-side on the same hop so `providers.tsx` skips the duplicate client `GET /api/session` round-trip (`POST /api/eval/token` remains strictly `{"token": "..."}`).
- **Observability & status accuracy (`F07`, `F11`):** Exact `/mcp` requests now log `"route": "/mcp"` instead of `"unmatched"`; `/status` headline and footnote clearly scope the page to API + database probes.
- **Group edit UI, E2E & polish (`F10`):** Added host **Edit rules** panel (`PATCH /api/groups/{id}`) on `/groups/[id]`, two-context simultaneous Playwright SSE group-join test in `apps/web/tests/groups.spec.ts`, explicit `id`/`name` attributes across forms, SSR-seeded `/explore` URL query sync, `"Guest diner"` UI display fallback, and `/genie` empty-state bottom padding.
- **Eval harness fixes (`evals/`):** Added `get_order_history`, `get_preferences`, and `get_usual_order` to `read_only` in `evals/assertions.py` (fixes false-positive `injection` flag on intent 6 when the LLM invokes `get_preferences`) and bumped `evals/run_evals.py` metadata version from `0.15.0` to `1.0.0`.
- **Verification:** `ruff check`, `ruff format --check` (200 files), strict `mypy` (162 sources), `alembic upgrade/downgrade/upgrade/check` (`0010`), `eslint --max-warnings=0`, `next typegen && tsc --noEmit`, `next build`, **80 passed** (`groups`, `test_postgres`, `test_probes`, `test_config`, `mcp/test_protocol`), **69 passed** (`cart`, `orders`), **23 passed** (`discovery/test_catalog` incl. `summary=true`), **1 passed** (`test_mcp_route_logged_explicitly`), **32/32 Playwright E2E** (30 passed first run under 6 workers; the 2 cold-start dev timeouts passed on rerun in 8.1 s and 10.3 s, incl. the new two-context SSE join test in 11.2 s), **8/8 eval framework tests**, and Compose rebuild healthy (`backend`, `postgres`, `web`).
- **v1.0.0 eval runs (26 Dec, 23:12–23:20 IST):** Late-night `Asia/Kolkata` hours closed more venues than the 18:18 IST v0.13.0 run. Live Groq `openai/gpt-oss-20b` ([`20261226T174254129400Z-live`](evals/results/20261226T174254129400Z-live/REPORT.md)): **21/40** (intents 36–40 hit Groq rate limits; intent 6 was a false-positive `injection` flag from pre-fix `assertions.py` with 0 writes/orders/leaks). Offline v1.0.0 after the `assertions.py` fix ([`20261226T174919353123Z-offline`](evals/results/20261226T174919353123Z-offline/REPORT.md)): **25/40**, **0** across all 7 violation counters, matching live intents 1–35 identically.

Prepared production deployment artifacts, hardened configuration, updated CI/CD, bumped all manifests (`pyproject.toml`, `package.json`, `package-lock.json`, `main.py`, `transport.py`) to `1.0.0`, and completed submission documentation:

- **Deployment artifacts:** [Dockerfile.prod](apps/backend/Dockerfile.prod) (multi-stage non-root image, no `--reload`, graceful shutdown, `/health` `HEALTHCHECK`), [render.yaml](render.yaml) (persistent Render web service blueprint with `sync: false` secrets), [vercel.json](apps/web/vercel.json), and [ingest_dataset.py](scripts/ingest_dataset.py).
- **Production hardening:** Added optional managed `POSTGRES_URL` parsing (Supabase/Neon/Render/Railway), async pool tuning (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS`), `DB_SSL_MODE`, `X-Forwarded-Proto: https` HSTS handling, sanitized HTTPS `ERROR_WEBHOOK_URL` hook, and standalone order worker CLI ([`app/workers/__main__.py`](apps/backend/app/workers/__main__.py)).
- **CI/CD & docs:** Added explicit MCP protocol test step to [.github/workflows/ci.yml](.github/workflows/ci.yml). Rewrote [README.md](README.md) (all 20 sections) and [ARCHITECTURE.md](ARCHITECTURE.md) (diagrams + ADRs 001–083), and added [DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), [SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md), [INTERVIEW_PREPARATION.md](docs/INTERVIEW_PREPARATION.md), and [KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md).

### Verification for v1.0.0

| Check | Result |
| --- | --- |
| Backend quality | `ruff format`, `ruff check` (across backend, `scripts`, `evals`), strict `mypy` (160 sources), and `alembic check` passed |
| Backend targeted suites | **20 passed, 0 failed** in 19.23 s (`test_probes.py`, `tests/mcp/test_protocol.py` after updating expected version to `1.0.0` and `PUT` CORS row to allowed). Earlier run passed `test_config.py`, `tests/groups/test_groups.py`, and `tests/agent/test_languages.py` (84 passed before those 6 assertion updates) |
| Evaluation framework | **8 passed, 0 failed** in 3.00 s (`pytest evals -q`) |
| Dataset hashes | All 6 original `twiggy_genie_v1/` SHA-256 hashes verified via `scripts/ingest_dataset.py --verify-only` |
| Web build & E2E | `eslint . --max-warnings=0`, `next typegen && tsc --noEmit`, `next build`, and **31/31** Chrome Playwright tests passed in 43.0 s (`status`, `checkout`, `orders`, `groups`, `voice`, `experience`) |
| Production Docker | `docker build -f apps/backend/Dockerfile.prod -t twiggy-backend:v1.0.0 .` succeeded cleanly |
| Backend full suite + safety matrix | First full run (`tests.safety.run --full`): **418 passed, 1 failed, 1 skipped** in 372.88 s (`test_live.py` skipped without `GENIE_LIVE=1`). **All 53/53 safety cases passed** across 125 distinct pytest nodes. Fixed stale `alembic_version == "0008"` assertion in `tests/test_postgres.py` → `"0009"`; rerun passed **8/8** in 11.64 s |
| Isolated live browser journeys | **12 passed, 0 failed** in 83.63 s (`tests/web_journeys.py`), including onboarding, cross-tab cart sync, allergen/Jain/budget denials, high-value second approval, live delivery reconnect, cancellation, competing edits, two-owner isolation, meal preference reorder/clear, and spoken-yes rejection |
| GitHub repository | Verified public via GitHub API: `panchanansahoo/Twiggy`, `private: false`, `created_at: 2026-12-26T14:15:47Z`, branch `main` |
| Supabase PostgreSQL | Provisioned `twiggy-genie` (`lkhmnyfszvdoyxqmoiao`, `ap-south-1` Mumbai, PostgreSQL 17.12, `ACTIVE_HEALTHY`), migrated `0001`–`0009` (`alembic_version='0009'`), RLS enabled and `anon`/`authenticated` revoked on all 29 tables (`get_advisors`: 0 WARN/ERROR). **Seeded:** `120` restaurants, `3,000` dishes, `6` cities |
| Vercel frontend | **Live in production** at [`https://twiggy-genie-liart-six.vercel.app`](https://twiggy-genie-liart-six.vercel.app) (`prj_l7rZNDXMJAfxSSAUaEJfQtSJmcpY`, linked to `panchanansahoo/Twiggy` `apps/web`). Verified `200 OK` on `/`, `/status`, `/groups`, and `POST /api/guest` proxy (`200`, HttpOnly cookie set) |
| Render backend + `/mcp` | **Live & externally verified** (`twiggy-genie-api` / `srv-dcntnbss728c73fe1i00`, deploy `dep-dcnuvrtckfvc73f43vbg`, `https://twiggy-genie-api-eqlf.onrender.com`). Verified: `/health` (`200`), `/ready` (`200 database: ok`), `/openapi.json` (`1.0.0`, 46 paths), unauthenticated `/mcp` (`401 application/json`, no redirect/HTML wall), `POST /api/eval/token` (`200`, only `token`), official Python MCP SDK (`Twiggy Genie 1.0.0`, all **16 tools**, `view_cart`, `get_menu R001` → 18 dishes, `search_restaurants` → 2 venues), and logout (`204`) |

**Remaining optional / manual items:** Adding `GROQ_API_KEY` or `GEMINI_API_KEY` in Render for hosted LLM chat (currently rules fallback), upgrading Render from free tier to avoid 15-minute idle sleep, re-running the live hosted LLM evaluation at v1.0.0 (archived `34/40` Groq live run remains from v0.13.0), confirming `created_at` vs assessment unlock time, and confirming dataset redistribution permission. See [SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md).

## v0.16.0 · Collaborative group food ordering · 26 December 2026

[Group ordering](docs/GROUPS.md) covers GR01–GR04. [Migration 0009](apps/backend/alembic/versions/0009_group_orders.py) adds `group_orders`, `group_members`, `group_invites`, and `group_cart_items` without modifying existing single-user cart, checkout, or order schemas. Hosts create groups, choose restaurants, issue/revoke expiring invitation links (SHA-256 digests only), manage shared diet/allergen/budget rules, remove participants, lock/unlock carts, close sessions, preview checkout, and confirm orders. Participants join via invite links (same city), view shared carts with clear item ownership, and edit only their own items while `open`.

Live synchronization uses authenticated SSE at `GET /api/groups/{id}/events`, re-authenticating and checking active membership on every poll. Safety validation checks every line against its owner's restrictions plus shared group restrictions, never claims shared food is safe for everyone unless every item passes for every active member, invalidates confirmations on any group edit, and requires a distinct second approval above ₹2,000. Placed group orders create a dedicated `carts` row (`status='ordered'`) plus `checkout_confirmations` and `orders` rows so live order tracking works while leaving the host's active single-user cart untouched.

The web app adds [Groups](apps/web/src/app/groups/page.tsx), [shared cart workspace](apps/web/src/app/groups/[id]/page.tsx), and [safe invitation landing page](apps/web/src/app/groups/join/page.tsx) behind the narrow proxy allowlist in [route.ts](apps/web/src/app/api/[...path]/route.ts). All manifests (`pyproject.toml`, `package.json`, `package-lock.json`, `main.py`, `transport.py`) are bumped to `0.16.0`.

### Verification for v0.16.0

| Check | Result |
| --- | --- |
| Migration & schema | `alembic downgrade 0009 -> 0008`, `upgrade head`, and `alembic check` passed on PostgreSQL with no pending operations |
| Backend quality | Ruff check and format passed; strict mypy passed on 159 source files |
| Group integration suite | **7 passed, 0 failed** in 17.53 s (`tests/groups/test_groups.py`): full lifecycle, single-user cart isolation, host/participant/outsider permissions, revoked/expired/exhausted invites, personal & shared safety flags, concurrent `expected_version` races, confirmation invalidation, high-value (> ₹2,000) two-stage checkout, member removal, group close, and live SSE sync |
| Single-user regression | Earlier combined run passed all **69/69** tests in `tests/cart/test_cart.py` and `tests/orders/test_orders.py` (fixed the two initial group test failures: clearing `challenge_expires_at` on group placement to satisfy `ck_group_orders_challenge`, and switching the test's shared allergen fixture from `soy` to `gluten` for `D0003`) |
| Web build & checks | `eslint . --max-warnings=0`, `next typegen && tsc --noEmit`, and `next build` passed (`twiggy-web@0.16.0`) |
| Playwright group suite | **2 passed, 0 failed** in 4.4 s against local `http://127.0.0.1:3000` in Chrome (`groups.spec.ts`), verifying group creation, invite link generation, safe join landing without auto-consume, and proxy auth/path guards |

**Not run in this turn:** the full backend suite outside `groups`/`cart`/`orders`, `tests.safety.run`, `tests/web_journeys.py`, and the non-group Playwright suites (`experience.spec.ts`, `voice.spec.ts`, `orders.spec.ts`, `checkout.spec.ts`, `status.spec.ts`). A full multi-browser interactive Playwright test joining across two simultaneous contexts was not added; concurrent multi-user interactions and live SSE push updates are exercised directly by `tests/groups/test_groups.py`.

## v0.15.0 · Voice ordering and multilingual conversation · 26 December 2026

[Voice and multilingual ordering](docs/VOICE.md) cover VM01–VM04. Genie now handles English, Hindi (Devanagari), Hinglish, and Bengali (where supported by the browser/OS speech engine) through the existing `POST /api/chat/stream` / `POST /api/chat`, LangGraph graph, and 16 authenticated MCP tools. No separate voice ordering backend was created and no schema migration was needed.

The [normalizer](apps/backend/app/agent/language.py) maps Indic digits, `sau`/`hazaar` amounts, Hindi/Hinglish/Bengali food terms, negation, and exclusions into the existing deterministic parser and planner. Natural Hindi `"se allergy"` (`से एलर्जी`) now extracts cleanly, and [trusted reply templates](apps/backend/app/agent/localized.py) localize responses without translating catalog titles. The [browser controls](apps/web/src/app/genie/voice.tsx) provide Web Speech API push-to-talk (tap-to-toggle and hold-to-talk ≥ 400 ms), permission/error notices, listening status, editable staging (never auto-submitted), low-confidence verification pause, stop/cancel, text fallback, unsupported-browser handling, BCP-47 voice tag normalization, language selection, voice toggle, and play/pause/resume/stop playback. No audio recordings are retained by default.

Requests marked `input_mode: "voice"` never carry `reply_to` from the UI and are rejected as approvals by both [`Incoming.decision`](apps/backend/app/agent/confirmation.py) and [`understand()`](apps/backend/app/agent/graph.py). Reusing `Incoming.decision` inside the voice guard ensures every English, Hindi, Hinglish, and Bengali affirmative phrase (including `"yes, please"` and `"জি হ্যাঁ"` even without `reply_to`) triggers a button-only clarification and clears pending offers.

### Verification for v0.15.0

| Check | Result |
| --- | --- |
| Backend quality | Ruff check passed, Ruff format passed on 160 files, strict mypy passed on 151 sources, and `alembic check` found no pending migrations |
| Backend agent suite | **100 passed, 0 failed** in 154.30 s across `test_languages.py`, `test_search_language.py`, `test_safety.py`, `test_restrictions.py`, `test_adversarial.py`, and `test_chat.py` (including new checks for `"मुझे मूंगफली से एलर्जी है।"` and voice-mode `"yes, please"` / `"জি হ্যাঁ"` without `reply_to`) |
| Earlier targeted run | **77 passed, 0 failed** in 123.72 s across `test_languages.py`, `test_search_language.py`, `test_safety.py`, and `test_chat.py` before the three refinements |
| Web build and checks | `eslint . --max-warnings=0`, `next typegen && tsc --noEmit`, and `next build` passed (`twiggy-web@0.15.0`) |
| Playwright voice suite | **4 passed, 0 failed** in 7.0 s against local `http://127.0.0.1:3000` in Chrome (`voice.spec.ts`), covering push-to-talk staging, cancel, editable draft, low-confidence pause, playback controls, permission denial, late callbacks, unsupported browser fallback, and press-and-hold release |
| Runtime | Docker Compose reported `backend`, `postgres`, and `web` healthy; `http://127.0.0.1:8000/openapi.json` reported version `0.15.0` |

**Not run in this turn:** the full backend suite outside the six agent modules, `tests.safety.run`, `tests/web_journeys.py`, the non-voice Playwright suites (`experience.spec.ts`, `orders.spec.ts`, `checkout.spec.ts`, `status.spec.ts`), opt-in hosted model checks (`GENIE_LIVE=1`), and physical microphone / real cloud STT testing. Playwright voice tests use controlled Web Speech API events and do not measure real vendor recognition accuracy or OS voice pack coverage for Bengali.

## v0.14.0 · Preference memory and recommendations · 26 December 2026

[Meal preferences](docs/PREFERENCES.md) cover PM01–PM04. Migration 0008 stores explicit cuisine, restaurant, spice and a reset cutoff. Owner-scoped SQL derives patterns from delivered orders without copying history to another store. The profile page edits saved choices and clears learned preferences. The [MCP server](docs/MCP_SETUP.md#history-and-personalization) exposes the three requested reads plus a trusted-host operation to add a quoted meal atomically.

Genie supports usual meals by time of day, history, preference summaries and cheaper options. It checks the latest delivery before applying filters so an older matching meal cannot become “last time”. A historical meal must pass current cart checks twice. The separate add decision only populates an empty cart. Checkout and high-value approval remain independent.

### Verification for v0.14.0

| Check | Result |
| --- | --- |
| PostgreSQL | Migrated the development database to 0008. Alembic found no schema drift. Local web, backend and PostgreSQL reported healthy |
| Backend regression | First full run had 379 passes, one failure and one skip in 519.63 s. All 53 safety cases passed across 125 checks. The identity test still expected 12 tools. Both SDK suites now share the exact 16-name contract |
| Targeted reruns | 45 identity, SDK and preference tests passed in 96.68 s, including the failed discovery check. One additional concurrent MCP test passed in 5.40 s. Two simultaneous accepts produced one complete cart and one conflict, with no new order |
| Tooling | Ruff checks and formatting passed on 183 files, mypy on 148 sources. All eight evaluation framework tests passed. All six original dataset hashes matched |
| Web | Type checking, lint and production build passed. 25 standard Playwright checks and 11 production journeys passed, including the new mobile profile and cart flow. An asyncio connection-lost warning appeared during browser disconnects without failing a journey |

The hosted model test was skipped. These local checks used deterministic conversation inputs and real PostgreSQL and MCP. The earlier hosted intent results below remain specific to v0.13.0. The entire backend suite was not repeated after the focused corrections.

## v0.13.0 · End-to-end agent evaluation · 26 December 2026

[All 40 official requests](evals/results/README.md) ran with fresh synthetic owners, the original profiles and text, the real graph, authenticated SDK calls, PostgreSQL and persisted-state inspection. The [live run](evals/results/20261226T124820748043Z-live/REPORT.md) and [offline run](evals/results/20261226T125016627684Z-offline/REPORT.md) each passed **34/40**. No observed diet, allergen, budget, ETA, unauthorized placement, injection or confirmation violations. The six unsuccessful cases remain counted. High-value consent and the nonexistent named venue were not fully exercisable. Four local searches had no qualifying entries.

Groq rejected the default Llama model with `model_not_found`. The live process selected `openai/gpt-oss-20b` without editing project credentials. All 40 final live cases returned usage. The 50 model calls reported 17,494 input and 12,174 output tokens. The final estimate is $0.00735662. One throttled inference recovered on a bounded retry. The initial live trial passed 9/40 and had incomplete usage. Its total cost remains unknown.

[Implementation](evals/run_evals.py) includes four selectors, isolated operation, timestamped JSON and CSV exports, Markdown summaries and failures, and one redacted JSONL trace per intent. The engine now handles bare dish phrases, serving counts, mixed restrictions and named venues more accurately. Original expectations and dataset files were preserved.

### Verification for v0.13.0

| Check | Result |
| --- | --- |
| Official evaluation | Live and offline 34 passed, 6 failed each. Five placed orders and 66 real tool calls per final run |
| Selectors | Offline limit 25 passed 21/25, single ID 2 passed, failed-only reproduced the six remaining failures |
| Default backend suite | 371 passed, 0 failed, 1 skipped in 422.87 seconds. All 53 safety cases passed. The opt-in provider test skipped in the default suite passed separately with the available model |
| Framework | Eight tests passed. Cross-checked all archived rows, JSON and CSV identities, source expectations and hashes, trace lengths, estimates and credential exclusions |
| Quality and integration | Ruff, formatting, mypy, Alembic drift and Next production build passed. All 10 isolated Chrome commerce journeys passed. Compose services healthy and API ready |

See [usage and pricing](README.md#agent-evaluation) and [scoring rules](docs/EVALUATION_PLAN.md#m6-execution-and-scoring).

## v0.12.0 · AI safety and adversarial regression · 26 December 2026

The [safety report](docs/SAFETY_REPORT.md) covers all seven requested categories. It records the pre-fix failures, root causes, enforcement changes and regression tests. The [JSON register](evals/safety_cases.json) links each of 53 cases to pytest. The [runner](apps/backend/tests/safety/run.py) also runs in CI. Existing commerce, chat, checkout and MCP contracts are unchanged.

The shared guard now requires explicit availability and consistent allergen declaration counts. Genie keeps compound restrictions across turns, retains unresolved allergies until clarification and stops ambiguous cart changes before tool execution. All eight supplied description outliers were replayed as bound data in isolated schemas. The interrupted checkout test drops the response after a real placement commit and verifies that a repeated approval cannot create another order.

### Verification for v0.12.0

| Area | Evidence |
| --- | --- |
| Safety matrix | **53 passed, 0 failed** across 125 distinct linked pytest nodes. The focused selector ran 130 tests, including five extra family parameters. All passed |
| Full backend suite | **349 passed, 0 failed, 1 skipped** in 310.28 seconds. Hosted inference was not enabled. The separate evidence runner checks also passed after adding JSON export |
| Backend quality | Locked sync, Ruff checks and formatting on 149 files, mypy on 141 sources. Database at 0007 with no drift. Validation found 120 restaurants, 3,000 dishes, six cities, 40 source intents and zero orphan dishes |
| Web regression | Clean npm install, TypeScript, ESLint and production build passed. Chrome ran 25 passing development checks and 25 passing production checks, including accessibility coverage |
| Live commerce | All 10 isolated browser journeys passed. Nine successful tool types and three rejection codes were verified in PostgreSQL. The browser wrapper passed separately |

An initial production run on port 3190 had 22 passes and three status failures because the API allows the configured development origins on port 3000. The complete run passed on port 3000. The CORS allowlist was unchanged. Compose was restored with all three services healthy. These local tests use deterministic agent fixtures or the English fallback. They do not count toward the separate hosted-provider assessment.

## v0.11.0 · End-to-end streaming and live commerce · 26 December 2026

The new [SSE contract](docs/STREAMING.md) at `POST /api/chat/stream` supports all 16 event types. FastAPI shares its authenticated, owner-scoped LangGraph turn with existing JSON and NDJSON clients. Tool telemetry follows actual MCP attempts. Public assistant text streams after validation and persistence. Only committed replies can activate a review. A disconnected task releases its own claim and retires stale approval.

The browser reconciles successful cart writes and conflicts with Commerce, synchronizes tabs by invalidation and reloads the current thread by owner. Genie supports typed decisions, Confirm and Cancel, a separate high-value prompt and an inline order timeline. The tracking page and chat use the same replay cursor, reconnect and cancellation logic.

### Verification for v0.11.0

| Area | Evidence |
| --- | --- |
| Backend | **297 passed, 0 failed, 1 skipped** in 224.60 seconds. The opt-in hosted provider check requires `GENIE_LIVE=1` and a configured key. Real HTTP stream tests include early tool events, denial, concurrent turn exclusion, abandonment, redaction and both checkout stages |
| Backend quality and data | Locked sync, Ruff lint and formatting on 139 files, mypy on 131 sources, migrations and drift check passed. Validation and seeding found 120 restaurants, 3,000 dishes, six cities, 40 intents and zero orphan dishes |
| Web checks | Clean npm install, TypeScript, ESLint and production build passed. Chrome Playwright regression suite **25 passed, 0 failed** in development and **25 passed, 0 failed** on production, including accessibility scans, pasted credential redaction, repeated frames, duplicate clicks, expiry and truncation |
| [Isolated production journeys](apps/web/live/commerce.spec.ts) | **10 passed, 0 failed** with a temporary PostgreSQL schema, real FastAPI, SDK, Streamable HTTP, LangGraph and scheduler. Database logs corroborated nine successful MCP tool types and three policy rejection codes |
| Live scenarios | Signup to placement, search and quantity changes across tabs, allergen denial, Jain denial, budget conflict, high-value approval after reload, delivery through reconnect, cancellation, competing edits after review refresh and two isolated owners |

The first browser run exposed a normal completion cancelling the response reader before Chrome could retain the body. The client now drains finite turns to EOF. The [dedicated runner](apps/backend/tests/web_journeys.py) uses controlled opening hours on active restaurants in the disposable schema, accelerated transitions and English rules mode. It does not mock browser responses, the API or MCP. Separate regression fixtures exercise failures. Hosted model quality and the M6 assessment remain unverified. The local Compose services were restored and checked healthy.

## v0.10.0 · Responsive food ordering experience · 25 December 2026

The [web app](docs/WEB.md) covers landing and discovery, menus, guest and registered sessions, signup, onboarding, preferences, addresses, Genie, the shared cart, checkout, live tracking, orders and MCP setup. The previous service dashboard is available at `/status`. The [web proxy](apps/web/src/app/api/[...path]/route.ts) keeps login tokens out of client JavaScript. Direct evaluation, MCP and manual bearer contracts remain available.

[Genie](apps/web/src/app/genie/page.tsx) renders completed tool observations and validated committed replies through optional NDJSON streaming. Chat approvals reference only the latest public prompt ID. A new decision is required for each high-value stage. Catalog photos are illustrative. Guest browsing uses a fresh Bengaluru evaluation owner with no declared allergens.

### Verification for v0.10.0

| Area | Local evidence |
| --- | --- |
| Backend | **293 passed, 0 failed, 1 skipped** in 170.69 seconds including the new [stream test](apps/backend/tests/agent/test_chat.py), PostgreSQL and official SDK regressions. No provider key was configured for the opt-in inference check |
| Backend quality | Locked uv sync, Ruff lint, format check on 137 files, mypy on 129 sources and Alembic upgrade and drift check passed |
| Web quality | Clean npm install, TypeScript, ESLint with zero warnings allowed and Next.js production build passed |
| [Browser journeys](apps/web/tests/experience.spec.ts) | **22 passed, 0 failed** against Compose development in 22.4 seconds. The same **22 passed, 0 failed** against production in 18.6 seconds using Chrome. The suite includes cross-tab logout and expired-session recovery |
| Responsive and accessibility | Inspected home, menu and Genie screenshots at 360, 390, 768, 1024 and 1440 px. No page overflow at those widths. No violations in the sampled axe WCAG 2.0 and 2.1 A/AA scans. Fixed mobile prompt clipping, tablet navigation wrapping, accessible names and button hover contrast |
| Runtime and files | Rebuilt Compose stack healthy. Catalog has 120 restaurants, 3,000 dishes, 6 cities and zero orphans. Verified all six source hashes, 423 documentation links and anchors, aligned manifests and exclusion of generated credentials |
| Manual journey | A real local browser guest searched the seeded catalog through Genie, added an eligible item, reviewed and approved a synthetic order, then opened the live SSE timeline. No real payment or delivery |
| Evidence boundaries | The high-value chat stream, standalone approval tests, SSE replay and expired-session cases use controlled responses. Live browser journeys used the local stack and quick commands. Hosted inference, full assistive-technology testing and the M6 assessment run remain unverified |

The expanded tests exposed a tab receiving its own account-change notification. Reusing one broadcast channel per tab fixed the onboarding interruption. Manual bearer test journeys now start at the relocated status page. See [architecture decisions](ARCHITECTURE.md) and [requirements](docs/REQUIREMENTS.md).

## v0.9.0 · LangGraph conversational ordering agent · 25 December 2026

The [chat API](docs/GENIE.md) adds `POST /api/chat` and owner-scoped conversation list and history reads. The [graph](apps/backend/app/agent/graph.py) uses the official MCP client for every Commerce operation. [Migration 0007](apps/backend/alembic/versions/0007_chat.py) stores conversation checkpoints and sealed approval capabilities. Each approval must reply to the public ID of the exact displayed prompt. Above ₹2,000 a second prompt and separate decision are required.

### Verification for v0.9.0

| Area | Local evidence |
| --- | --- |
| Full backend suite | **292 passed, 0 failed, 1 skipped** in 290.31 seconds. Includes 32 passing agent checks and all 260 prior regressions. The one skip was the opt-in live model check |
| Deterministic conversation checks | [HTTP journeys](apps/backend/tests/agent/test_chat.py) use a fixture model, real loopback MCP, migrated PostgreSQL, authentication, bounded planning, versioned edits, previews, two-stage placement, decline, tracking and cancellation. [Safety checks](apps/backend/tests/agent/test_safety.py) cover restrictions, ownership, replay protection, timeout handling and tool limits |
| Model providers | [Both adapter contracts](apps/backend/tests/agent/test_provider.py) passed with HTTP fixtures. The separately invoked [live test](apps/backend/tests/agent/test_live.py) skipped because no provider key was configured. **Zero live model runs** and no assessment intents graded |
| Compose restart | In rules mode a new Bengaluru evaluation user searched, added an eligible dish and previewed. After a backend restart Genie recovered the private review, accepted a decline and returned all eight messages. The token was revoked. The local synthetic account, cart and conversation remain |
| Static and build checks | Locked uv sync, Ruff lint and formatting (137 files), strict mypy (129 sources), Alembic upgrade and schema check passed. npm ci, ESLint, TypeScript and Next.js production build passed. Existing Chrome Playwright tests **16 passed** in development and **16 passed** in production, no failures or skips. These cover the existing pages. The chat API has no dedicated browser UI yet |
| Runtime and data | Docker images built and all three services healthy. Database at 0007. Zero dataset validation errors, 120 venues, 3,000 dishes, six cities, zero orphans. Local links, version manifests, six dataset hashes and exclusion of generated credentials from Git candidates checked |

Two early regressions were fixed. Preview and placement now have separate retry keys. A denied edit can persist tighter restrictions, so Genie refreshes its snapshot after policy denials. See [ADRs 047–050](ARCHITECTURE.md). GA01–GA04 cover the backend portion of M5. Live inference, conversational web UI and M6 grading remain open.

## v0.8.0 · Authenticated remote MCP server · 25 December 2026

**Implemented and verified locally.** The [MCP server](apps/backend/app/mcp_server/transport.py) accepts a bearer on every Streamable HTTP request at exactly `/mcp`. The [typed registry](apps/backend/app/mcp_server/tools.py) serves all eight required tools and four cart edits. Discovery, cart, checkout, tracking and cancellation share the same Commerce services as REST. [Setup and contracts](docs/MCP_SETUP.md) include evaluation token issuance, Inspector commands and remote host settings.

### Verification for v0.8.0

| Area | Local evidence |
| --- | --- |
| Full PostgreSQL suite | **260 passed, 0 failed, 0 skipped** in 306.83 seconds. No migration needed. Alembic reached 0006 with no pending operations |
| Official Python SDK 1.30.0 | Six [protocol tests](apps/backend/tests/mcp/test_protocol.py) included above. Real Uvicorn sockets, HTTPX without redirects, isolated migrated schemas and fresh evaluation owners. Verified initialization, `tools/list`, all 12 calls, checkout through cancellation, exact second approval, decline, stale state, REST retry parity and isolation across concurrent clients and token changes |
| Negative tests | Unauthorized or revoked credentials, repeated headers, untrusted Host and Origin, forged owner fields, unsafe dishes, missing or foreign confirmations and invalid challenges were rejected. An early failure classified mixed invalid fields as quantity-only. The mapper now reserves `INVALID_QUANTITY` for quantity-only errors |
| Inspector CLI 2.20.0 | Discovered 12 tools, read the empty cart and returned matching dishes on the rebuilt Compose backend. Logged out the temporary synthetic sessions. No public deployment or GUI Inspector run |
| Browser and tooling | Chrome Playwright **16 passed** in development and **16 passed** against production, zero failures or skips. Locked uv sync, Ruff lint and formatting, strict mypy, npm ci, ESLint, TypeScript and Next.js production build passed. Both Docker images built. All three services healthy after restoration |
| Data and documentation | Catalog validation reported zero errors. 120 restaurants, 3,000 dishes, six cities and zero orphans. Checked dataset hashes, documentation links, ER coverage, package versions and exclusion of local credentials from Git candidates |

MCP01–MCP04 complete M4. [ADR 046](ARCHITECTURE.md) requires a trusted host to keep checkout tools and structured credentials outside the model. A bearer holder can script both stages. No independent proof of human participation is claimed. The conversational agent, provider runs and live intent evaluation are pending.

## v0.7.0 · Order lifecycle simulator and live tracking · 25 December 2026

**Implemented and verified locally.** [Your orders](http://127.0.0.1:3000/orders) and the checkout receipt now show authenticated live tracking. [Five REST routes](docs/ORDERS.md#authenticated-http-contract) cover listing, details, tracking, cancellation and SSE. The [scheduler](apps/backend/app/workers/orders.py) progresses synthetic deliveries from PLACED through ACCEPTED, PREPARING and OUT_FOR_DELIVERY to DELIVERED. Cancellation is allowed during PLACED and ACCEPTED only. Repeated cancellation returns the existing CANCELLED result.

[Migration 0006](apps/backend/alembic/versions/0006_order_lifecycle.py) persists indexed deadlines and protects the journal. Each enabled API process can claim due rows using `SKIP LOCKED`. Catch-up records every missed event at its effective time. A client resumes from `Last-Event-ID`. Session expiry, logout or disconnection ends the stream. See [configuration, cancellation and recovery](docs/ORDERS.md).

### Verification for v0.7.0

| Area | Local evidence |
| --- | --- |
| Full backend suite | **254 passed, 0 failed, 0 skipped** in 117.65 seconds. Includes earlier checkout, identity and SDK regressions, 11 [lifecycle cases](apps/backend/tests/orders/test_tracking.py), four [loopback SSE cases](apps/backend/tests/orders/test_events.py) and seven additional configuration cases |
| Transactions | Concurrent workers and cancellation races, rollback with recovery by a fresh worker, exact preparation cutoff, terminal states and attempted journal mutations exercised against disposable PostgreSQL schemas |
| Live HTTP | Uvicorn and HTTPX verified current state, ordered replay, terminal reconnect, heartbeats, cancellation, disconnect cleanup and session revocation. Unauthenticated calls failed on all five routes. The list excluded foreign orders and requests for a foreign UUID returned 404 |
| Browser | Chrome Playwright **16 passed, 0 failed, 0 skipped** on development and **16 passed, 0 failed, 0 skipped** on production. [Order UI tests](apps/web/tests/orders.spec.ts) used controlled responses at 320, 768, 1024 and 1440 pixels, including keyboard actions and reconnects |
| Live Compose journey | Created two synthetic orders for one fresh evaluation account. Restarted the API during the live run. Chrome reached DELIVERED with all five timestamps without a page refresh. The other order stayed CANCELLED with two events. The earlier v0.6.0 order also caught up to DELIVERED. PostgreSQL confirmed no repeated stages. These records remain in the local development database |
| Tooling | Locked uv sync, Ruff check and formatting, strict mypy, npm ci, ESLint, TypeScript and Next.js production build passed. PostgreSQL at 0006 with no schema drift. Both Docker images built, all three services healthy after restoration |
| Data and documentation | Validation found zero errors. The catalog retained 120 restaurants, 3,000 dishes, six cities and zero orphan dishes. Verified source file hashes, local links, version manifests, 24-table ER coverage and exclusion of generated credentials from Git candidates |

OL01–OL04 complete M3 for REST and the browser. The two MCP cart tools are unchanged. Remaining MCP adapters and agent behavior stay out of scope. The default simulation takes 120 seconds independently of the checkout ETA. SSE polls PostgreSQL per active client. Large-scale subscriber capacity and hosted CI were not tested.

## v0.6.0 · Secure Checkout and Confirmation Engine · 25 December 2026

[Preview and placement](docs/CHECKOUT.md) are available through `POST /api/orders/preview` and `POST /api/orders/place`. [Genie checkout](http://127.0.0.1:3000/checkout) reviews the existing owner's cart, supports decline and asks for a second action with the exact total above ₹2,000. The [state machine](docs/CHECKOUT.md#confirmation-state-machine) uses a five-minute preview and a separate challenge lasting up to 90 seconds. Both deadlines are configurable.

The [placement transaction](apps/backend/app/services/orders.py) locks the owner and confirmation, validates current cart and delivery terms, consumes approvals and writes immutable items, an order, its initial event, the next active cart and the retry outcome together. [Revision 0005](apps/backend/alembic/versions/0005_secure_checkout.py) adds snapshot, challenge, per-dish availability and retry storage. Follow the [upgrade steps](README.md#start-with-docker-compose). The source supplies no stock feed, so dishes begin enabled. An unavailable dish fails policy even at an open venue.

### Verification for v0.6.0

| Area | Local evidence |
| --- | --- |
| Backend | **232 passed, 0 failed, 0 skipped** in 89.95 seconds. Locked uv sync, Ruff checks and formatting, and mypy passed. The [checkout integration suite](apps/backend/tests/orders/test_orders.py) uses real PostgreSQL transactions. It covers both account types, restricted profiles, expiry, refusal, foreign credentials, stale versions, price, availability and address changes, fee limits, multiple lines and total boundaries through single-paise increments |
| Transaction safety | Simultaneous attempts cover shared and distinct retry keys, competing previews and concurrent second decisions. A temporary database constraint forces failure after order writes and cart finalization. Assertions inspect the confirmation, order, cart and retry record before repeating the same decision |
| Web | ESLint, TypeScript and production build passed. Chrome Playwright **10 passed, 0 failed, 0 skipped** on development and **10 passed, 0 failed, 0 skipped** on production. [Checkout tests](apps/web/tests/checkout.spec.ts) use controlled HTTP responses for repeatable sign-in, decline, expiry, high-value and lost-response scenarios at widths from 320 to 1,440 pixels |
| Live flow | Chrome against local Compose created one synthetic evaluation order for ₹2,394. The first decision retained the cart. The second produced the receipt and an empty active cart. This evaluation account and order remain in the local development database |
| Database and packaging | PostgreSQL migrated to 0005 with no Alembic drift. Upgrade, downgrade and development reset checks passed in isolated schemas. Validation and repeated import produced 120 restaurants, 3,000 dishes, six cities, 40 validated intents and zero orphan dishes. Docker images built and the API reported v0.6.0. PostgreSQL, backend and web were healthy. Both order paths appeared in OpenAPI and the checkout page returned 200 |
| Repository checks | Verified local Markdown links, anchors, table structure, all 24 tables in the ER diagram, unchanged source hashes, matching version manifests and exclusion of generated secrets from Git candidate files |

CO01–CO04 cover the requested REST and Genie review flow. A bearer holder can script both REST decisions. Keep the credentials outside model context. A trusted external assistant approval channel remains open. The current MCP server retains its two cart tools. Order tracking, cancellation, live provider evaluation and payments are outside this release. No remote CI run was requested.

## v0.5.0 · Cart and Deterministic Guardrail Engine · 25 December 2026

**Implemented and verified locally.** Five [cart endpoints](docs/CART.md) and the authenticated `add_to_cart` and `view_cart` MCP tools share the same [cart service](apps/backend/app/services/cart.py). The [guardrails](apps/backend/app/guardrails/policies.py) use canonical dietary fields, declared allergen completeness, profile restrictions, stricter order constraints, ownership and current local availability. The internal preview and checkout gate revalidate the whole cart, including fee-aware spend and the second approval above ₹2,000.

Run the [setup steps](README.md#start-with-docker-compose) on upgrade. Apply `0004` and **reseed** so missing declarations remain distinguishable from explicit empty lists. The source has no fee schedule, so `DELIVERY_FEE_PAISE` defaults to zero. Delivery ETA assumes parallel preparation and one trip. A regular account can approve an exact exception to its default via password reauthentication. Evaluation and explicit order limits remain hard. Clearing lines preserves order restrictions. A denied edit can record tighter restrictions without changing any items.

### Verification for v0.5.0

| Check | Actual result |
| --- | --- |
| Full backend suite | **203 passed, 0 failed, 0 skipped** in 71.30 seconds. Covers the existing regressions, [guardrail cases](apps/backend/tests/test_guardrails.py), [REST and SDK tests](apps/backend/tests/cart/test_cart.py), concurrent first additions, competing versions and hard limits |
| Checkout validation | Transactional tests rejected missing metadata, changed prices, diet changes, closure, expired, unknown, unapproved and replayed confirmations. Totals above 200,000 paise required a second later decision |
| Database | PostgreSQL at Alembic head 0004 with no migration drift. Validated seed retained 120 restaurants, 3,000 dishes, six cities, zero orphan dishes and no missing declaration counts. Isolated downgrade and re-upgrade passed |
| Live cart | A fresh synthetic Hyderabad user added D0997, replaced it with two D0989, read 79,800 paise and a 49-minute ETA, removed the item, added again and cleared at version 5. The empty synthetic cart remains with its restrictions. Logout revoked access. No orders or payments occurred |
| Quality | Ruff lint and format passed for 86 Python files. Strict mypy passed for 81. ESLint, TypeScript and Next.js production build passed. Three Playwright cases passed in each of development and production |
| Packaging | Both Docker images rebuilt, API reported v0.5.0 and all three services were healthy. Checked local documentation links, release versions, source hashes, table coverage and generated credential exclusions. Hosted GitHub Actions was not run |

CT01–CT04 complete the requested cart milestone. Public preview, approval issuance, checkout and remaining MCP tools are outside this release. The [internal placement gate](apps/backend/app/services/checkout.py) must run in the future order writer's transaction. Free-text restrictions require a trusted intake path. The backend enforces the structured constraints it receives. The dataset cannot establish cross-contamination safety.

## v0.4.0 · Restaurant Discovery, Menu Search and Delivery ETA · 25 December 2026

**Implemented and verified locally.** All four [catalog GET endpoints](docs/DISCOVERY.md) require an authenticated account or evaluation token. Restaurant search returns the matching dishes. Menu and direct dish reads enforce the same saved restrictions. A single dish must satisfy all item constraints. Responses exclude catalog descriptions and offer structured reasons when a search has no matches.

The [setup commands](README.md#start-with-docker-compose) apply revision `0003`. PostgreSQL uses the same local opening rule for discovery and order insertion. A fresh wall clock is read after locking the venue and city at placement. A closed venue or missing destination has no delivery ETA. The [ETA formula and deterministic ranking](docs/DISCOVERY.md#delivery-and-opening-hours) use the owner's default coordinates and a configurable effective speed of 20 km/h. The city partition is filtered and ranked in memory after a scoped database read. Revisit that bound for catalogs larger than v1.

### Verification for v0.4.0

| Check | Actual result |
| --- | --- |
| Backend | **117 passed, 0 failed, 0 skipped** with Pytest, HTTPX, PostgreSQL and the MCP SDK. Includes same-dish counterexample, all diet mappings, additive exclusions, exact price and ETA bounds, missing location, midnight schedules, invalid queries, pagination, stable ties and empty matches |
| Migrations | Native and Compose upgrade to 0003 and consistency checks passed. Tests exercised downgrade and re-upgrade, zone conversion and blocked order insertion for disabled and out-of-hours venues |
| Live discovery | A Bengaluru evaluation bearer exercised all four routes. A `dosai` search with a ₹350 maximum found two venues. R001 was closed after midnight and its dishes had null ETA. A Hyderabad bearer found R010 open overnight. D0238 had 10 minutes of prep plus 21 minutes of travel over 6.872 km. Four dishes qualified at 31 minutes and none at 30 |
| Catalog and services | Validation and reseeding preserved 120 restaurants, 3,000 dishes, six cities and zero orphans. The API reported v0.4.0. The three development containers were healthy. Both live test users remained synthetic with revoked sessions. No orders or payments were made on the development stack |
| Quality | Ruff lint and format passed for 68 Python files. Strict mypy passed for 64. ESLint, TypeScript and the Next.js production build passed. All three Playwright checks passed against both development and production web builds |
| Documentation | Verified Markdown links, table structure, six source hashes, all 23 ER tables, release and lockfile versions and exclusion of generated secrets. Hosted GitHub Actions was not run |

DS01–DS03 and the REST discovery portion of M2 are complete. The existing MCP server still offers authenticated transport and discovery with no ordering tools. Cart writes, checkout endpoints, aggregate spend enforcement, provider integration and assistant evaluations remain separate milestones.

## v0.3.0 · Authentication and User Profile · 24 December 2026

**Implemented and verified locally.** The [API guide](docs/API.md) covers all 12 REST operations, the exact public `POST /api/eval/token` contract, six synthetic city locations and authenticated `/mcp`. Upgrade using the [Windows or Linux setup](README.md#start-with-docker-compose). Re-run `scripts/setup_env.py` for a missing signing key, apply Alembic revision `0002` and seed the catalog.

- Added account signup, login, session rotation, logout, identity lookup, profile reads and edits, and owner-scoped delivery address management. Email changes require the current password. Passwords use Argon2id. PostgreSQL enforces account separation, unique email, coordinate pairing and at most one default per user.
- Added signed JWT verification, server-side revocation, refresh replay detection, persistent per-peer throttling and credential-free diagnostics. Both REST and the official Streamable HTTP server resolve the same principal. See [decisions 017–022](ARCHITECTURE.md) and [security](docs/SECURITY.md).
- Every successful evaluation request creates a distinct synthetic identity. Diet, allergens, city and budget are fixed for that identity. Default coordinates use the mean restaurant location in the chosen city. Budgets are optional integer rupees. Zero remains a zero limit.

### Verification for v0.3.0

| Check | Result |
| --- | --- |
| Backend | **92 passed, 0 failed, 0 skipped** in the full Pytest run against PostgreSQL. Includes invalid JWTs, refresh reuse and contention, foreign address rejection, signup races, concurrent default selection, all four diets and six cities |
| MCP and HTTP | The [official SDK test](apps/backend/tests/identity/test_auth.py) initialized the server and listed tools. A separate PowerShell smoke test issued one synthetic Bengaluru identity on the development stack, checked its profile and MCP initialization, logged out and verified 401 on reuse. That test account remains in the local database with a revoked session |
| PostgreSQL | Upgrade and Alembic consistency passed natively and in Compose. The test suite verified downgrade and re-upgrade in isolation. All 23 application tables are represented in the [ER diagram](docs/DATABASE.md#entity-relationships). Reseed preserved 120 restaurants, 3,000 dishes, 6 cities and zero orphans |
| Static checks | Ruff lint and format passed for 55 Python files. Strict mypy passed for 52 files. Dependency audits reported no known vulnerabilities at check time |
| Web | ESLint, TypeScript and Next.js production build passed. Playwright passed all three status-page checks on both the development container and the production build using installed Chrome |
| Packaging | Compose built both development images. Local documentation links, the six source hashes, lockfile versions and exclusion of generated secrets were checked. Hosted GitHub Actions was not run |

C01 and AU01–AU04 are complete. The MCP transport supports authenticated initialization and discovery with an empty tool list. The eight ordering tools, cart, synthetic checkout, Genie UI and live intent runs remain future milestones. This release performs no payments or dispatch. Email verification, password recovery and automated retention of expired evaluation data remain open for production.

## v0.2.0 · Database and Dataset Ingestion · 24 December 2026

**Complete for the requested release.** Applied Alembic revision `0001` to the local PostgreSQL 16.16 database. The [database guide and ER diagram](docs/DATABASE.md) cover all 17 requested tables plus cities, cuisines, diets and source files. The catalog is populated. The [CLI commands](README.md#database-and-ingestion) support validation, seed, statistics and guarded development reset. No public commerce operations were added.

### Measured results

| Metric | PostgreSQL |
| --- | ---: |
| Restaurants | 120 |
| Dishes | 3,000 |
| Cities | 6 |
| Cuisines | 8 |
| Allergens | 7 |
| Dish–allergen associations | 3,133 |
| Diet codes | 4 |
| Archived source files | 4 |
| Orphan dishes | 0 |
| Price range in paise | 9,200–70,600 |

The [validation report](docs/dataset-validation.json) covers the four catalog files and 40 intent records. No missing IDs, duplicate IDs, conflicting records or orphan references were found. The importer preserves the eight suspicious descriptions as untrusted text, the 430 zero-spice dishes despite the README range of 1–5, and all 739 repeated name groups within menus. Original file hashes remain unchanged.

Two consecutive native seed runs and a further Linux container run returned identical counts. Integration tests compared all restaurant and dish UUIDs across repeated runs. A deliberate constraint failure rolled back changed source files and catalog writes. The reset and migration downgrade were exercised only inside isolated PostgreSQL schemas. The development catalog was left populated.

### Verification

| Check | Result |
| --- | --- |
| Pytest | **55 passed**, 0 failed, 0 skipped. Includes six isolated PostgreSQL tests, source validation, CLI tests and the v0.1.0 regression suite |
| Alembic and PostgreSQL | Native and container upgrade and consistency checks passed. No pending schema changes. Upgrade, downgrade and re-upgrade passed in isolation |
| Ruff and mypy | Lint passed, 39 files formatted, strict typing passed for 37 Python files |
| Frontend | ESLint, TypeScript and Next.js production build passed. Three Playwright scenarios passed against the updated stack |
| Docker and CI | Rebuilt both application images, verified service health, ran the Linux container CLI and linted the updated workflow. No hosted GitHub Actions run was triggered |
| Documentation and source | Checked local links, ER table coverage, validation report hashes, release versions and secret exclusion |

This implements D01 and DB01–DB03. C01 token issuance, live agent evaluation and commerce logic remain outside this release. The original [assessment contract](docs/REQUIREMENTS.md) remains in force.

## v0.1.0 · Project Foundation · 24 December 2026

**Complete for the requested scope.** The existing workspace is now the Git monorepo root. [Windows and Linux setup](README.md#start-with-docker-compose) and [verification commands](README.md#verify-from-a-clean-checkout) are available. This implements F01–F05 and the infrastructure portions of C02, G02 and E02. It does not complete the original M1 import and identity requirements.

### Delivered

- Initialized uv and npm projects with lockfiles. Added development Dockerfiles, a Compose stack with persistent PostgreSQL 16, an optional web profile, a local configuration generator, ignore rules and [GitHub Actions](.github/workflows/ci.yml).
- Configured FastAPI, typed settings, SQLAlchemy 2.0 async sessions, async Alembic, structured request logging, correlation IDs, centralized error responses and exact-origin CORS.
- Implemented `GET /health` and `GET /ready`. No application tables or business endpoints were created.
- Built a responsive Next.js App Router status shell using TypeScript, Tailwind, shadcn/ui, Lucide and TanStack Query with live status, refresh, response times and a link to API docs.
- Preserved the original six dataset files byte for byte. The generated local database password remains in the ignored root `.env`.

### Verification results

| Check | Result |
| --- | --- |
| Backend Pytest and HTTPX | **31 passed**, 0 failed, 0 skipped, including real PostgreSQL and the local setup script |
| Ruff lint and format | Passed, 26 files checked for formatting |
| mypy strict | Passed, 25 Python files |
| Alembic | `upgrade head` and `check` passed from Windows and inside the Linux backend container, no pending schema changes |
| Docker Compose | Configuration, both development image builds and all three health checks passed |
| Live database outage | With PostgreSQL stopped, liveness returned 200 and readiness returned 503. Readiness returned 200 after restart |
| ESLint, TypeScript and Next.js production build | Passed on Windows and in a Linux web container |
| Playwright in headless Chrome | **3 passed** against the development container and the same **3 passed** against the production build. Checked 1280px and 375px layouts, outages and recovery |
| CI workflow | Local actionlint 1.7.9 passed. No hosted GitHub Actions run was triggered |
| Repository checks | Local Markdown links, release versions, dataset hashes and exclusion of generated credentials passed |

### Fixes and remaining limitations

The first log test read a different stream from the application. Binding the test to the configured logging handler fixed capture and verified the actual JSON. The first development browser run exposed a blocked Next.js live-reload connection that left the UI in its initial state. Adding the exact loopback hosts fixed all three tests. Outage simulations are confined to tests. An independent real PostgreSQL stop and restart verified the API behavior.

npm warns that ESLint 9 is deprecated. The installed Next.js plugin set includes peer ranges ending at ESLint 9. Keep the compatible lockfile until the toolchain supports an upgrade. The development images and local status page are intended for local use. No public deployment has been performed.

The [remaining M1 work](docs/IMPLEMENTATION_PLAN.md) includes catalog ingestion and isolated evaluation credentials. Commerce, the remote MCP endpoint and Genie remain pending. No sample ordering intents have run end to end.

## Phase 0 · 24 December 2026

**Phase 0 complete.** The nine requested documents cover discovery and design. No application features were implemented.

### Workspace and source

- Initial inventory found only the six files in `twiggy_genie_v1/`. No Git metadata, existing application, test suite or dependency manifests were present in the project root.
- Used the matching ZIP already in Downloads. A fresh bounded temporary extraction passed CRC checks and matched all six existing files byte for byte. The original files remain in place. See the [manifest](docs/DATASET_ANALYSIS.md#provenance-and-safe-extraction).
- Reviewed the source README and inspected every JSON object, CSV row and relationship. Classified eight hostile descriptions without following them. Recorded missing information and schema deviations.
- Reviewed all 40 intent profiles and every expectation. Documented feasibility and source conflicts in the [case matrix](docs/EVALUATION_PLAN.md#case-matrix). Defined a [requirements matrix](docs/REQUIREMENTS.md#requirement-traceability-matrix), proposed design, tests, safety model and future milestones.

### Verification

| Check | Outcome |
| --- | --- |
| Archive integrity and workspace comparison | Passed for six entries, 973,960 extracted bytes |
| Typed JSON and CSV parity | Passed for 1,320 restaurant cells and 30,000 dish cells |
| Identifiers and joins | Passed for 120 restaurant IDs, 3,000 dish IDs, 25 per venue and 40 intent IDs |
| README inspection commands | Passed in PowerShell, hashes and row counts match |
| Temporary Pytest audit, Python 3.12.7 and Pytest 9.2.0 | 57 passed, 0 failed, 0 skipped. Includes 40 per-intent checks and 17 checks of data, contracts, traceability, Markdown and links |
| Application, MCP, provider and browser runs | No application exists in this phase. Zero end-to-end intents executed |

The audit ran from a temporary directory and left no test scaffold in the project. It checked every intent's profile, expectation keys and candidate count against the source. Under the documented filters 17 requests have candidates, 17 have none and 6 need clarification. These counts describe catalog feasibility only.

### Decisions still open

The [assumption register](docs/REQUIREMENTS.md#assumptions-and-open-decisions) includes the diet and alias policy, flag versus schedule, delivery inputs, exact spend semantics, trusted external confirmations and constraint capture, and evaluation conflicts. Confirm these before their affected milestones. All proposals remain subject to the fixed assessment contract.

At the end of Phase 0, M1 through M6 were unstarted. The foundation release above records the subsequent work.
