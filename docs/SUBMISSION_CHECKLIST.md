# Assessment submission checklist · v1.0.0

Status is recorded honestly against verified evidence in this workspace. Unchecked items require user credentials, external cloud provisioning, or organizer confirmation.

## Public contract & core features

- [x] `POST /api/eval/token` returns `{"token":"..."}` and creates a fresh isolated user per valid request.
- [x] Authenticated remote Streamable HTTP MCP server at exact `/mcp` path (no redirect, no HTML login page).
- [x] All 8 mandatory MCP tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) plus 4 cart edits, 3 preference/history reads, 1 atomic meal add, and 6 intelligent-memory tools (22 tools total).
- [x] Single Commerce service and policy layer shared across REST, MCP, and Genie LangGraph agent.
- [x] Preserved source IDs (`R001`–`R120`, `D0001`–`D3000`), integer paise arithmetic, and read-only `twiggy_genie_v1/` integrity.
- [x] Deterministic diet, allergen, completeness, budget (fee-inclusive), ETA, and opening-hours checks (including PostgreSQL placement trigger).
- [x] Immutable checkout previews, expiring single-use confirmations, and distinct second approval strictly above ₹2,000.
- [x] Persistent synthetic order lifecycle simulator (embedded or standalone `python -m app.workers`) with resumable SSE tracking and idempotent cancellation.
- [x] Responsive Next.js ordering UI with authenticated SSE chat streaming (`POST /api/chat/stream`), voice/multilingual support (`v0.15.0`), preference memory (`v0.14.0`), and collaborative group ordering (`v0.16.0`).

## Security & privacy

- [x] No committed `.env`, keys, or secrets (verified across all tracked files before push).
- [x] No credentials in frontend bundles (`twiggy_session` is an HttpOnly `Strict` cookie via same-origin proxy).
- [x] No authentication tokens, SQL parameters, or approval secrets in structured JSON logs or model context.
- [x] Strict owner isolation across carts, orders, conversations, preferences, and groups (`404` on foreign resources).
- [x] No exposed database administration endpoints.
- [x] Sanitized error responses with `request_id` correlation and optional sanitized HTTPS `ERROR_WEBHOOK_URL`.
- [x] Per-route PostgreSQL-backed rate limits (`AUTH_LIMIT_PER_MINUTE`, `EVAL_LIMIT_PER_MINUTE`, `API_LIMIT_PER_MINUTE`).
- [x] Zero real payment, charge, or physical delivery side effects.
- [x] No audio recordings captured or retained by default for voice input.

## Repository, CI/CD & documentation

- [x] GitHub repository connected and pushed (`https://github.com/panchanansahoo/Twiggy.git`, branch `main`).
- [x] GitHub Actions CI workflow (`.github/workflows/ci.yml`) covering Ruff, mypy, Alembic, dataset validation/seeding, Pytest, PostgreSQL integration, safety matrix, MCP protocol tests, eval framework tests, web lint/typecheck/build, Playwright E2E, and isolated live commerce journeys.
- [x] Production Dockerfile (`apps/backend/Dockerfile.prod`), Render Blueprint (`render.yaml`), Vercel config (`apps/web/vercel.json`), and `.env.example`.
- [x] Reproducible dataset verification/seeding script (`scripts/ingest_dataset.py`).
- [x] Complete `README.md` (all 20 sections), `ARCHITECTURE.md` (diagrams + ADRs), `docs/DEMO_SCRIPT.md`, `docs/INTERVIEW_PREPARATION.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/VOICE.md`, and `docs/GROUPS.md`.

## Completed cloud & repo milestones

- [x] **Public GitHub repository verified:** `https://github.com/panchanansahoo/Twiggy` (`private: false`, created `2026-12-26T14:15:47Z`, branch `main`). Confirm timestamp against your assessment unlock time.
- [x] **Supabase PostgreSQL provisioned, migrated & seeded:** `twiggy-genie-sg` (`hueokkbnulnkwyqqtruw`, `ap-southeast-1` Singapore, PostgreSQL 17.12, `ACTIVE_HEALTHY`; prior Mumbai project `lkhmnyfszvdoyxqmoiao` paused). Migrations `0001`–`0013` applied (`alembic_version='0013'`), RLS enabled across all 33 tables (`get_advisors`: 0 WARN/ERROR), and catalog seeded (`120` restaurants, `3,000` dishes, `6` cities).
- [x] [Vercel web application](https://twiggy-genie-liart-six.vercel.app) deployed from the public GitHub repository. The [MCP guide](https://twiggy-genie-liart-six.vercel.app/mcp-guide) renders the external API host.
- [x] [Render API](https://twiggy-genie-api-eqlf.onrender.com/ready) on the Free plan. The initial Groq check on `f95566e` reported 16 typed tools, provider mode, owner isolation and one simulated Mumbai order placed, tracked and cancelled. See [progress](../PROGRESS.md) for later checks.

## 27 December release verification

- [x] [Release ccde6d4](https://github.com/panchanansahoo/Twiggy/commit/ccde6d401b826f715cac5ad9f24f498c0f4fc282) deployed to Vercel and Render (earlier snapshot prior to `0012`–`0013`; see [progress](../PROGRESS.md) for current `0013` live deploy).
- [x] The [public web app](https://twiggy-genie-liart-six.vercel.app), Genie, Groups, Safety Lab and MCP guide all returned 200. The deployed Lab showed 53/53 saved regressions, one approval at ₹2,000 and two at ₹2,001.
- [x] All nine hosted Playwright checks passed across group invitations, two browser sessions, simulated speech and the Safety Lab. The two-owner group API rehearsal separately verified both diners' edits, denied participant locking, recovered one receipt on retry and cancelled the simulated order.
- [x] On the public API after 10 AM, a Groq turn returned options, all eight required MCP tools succeeded and the synthetic Bengaluru order was cancelled.

## Submission and remaining checks

- [x] The public repository was created at 19:45 IST on 26 December, after the stated 21 December cutoff.
- [ ] **Verify dataset redistribution permissions:** `twiggy_genie_v1/README.md` does not include an explicit open-source redistribution license. Confirm with India AI Open organizers whether raw snapshot files may remain in a public repository; if not, remove `twiggy_genie_v1/` from Git history and direct evaluators to supply their own copy via `scripts/ingest_dataset.py --source <path>`.
- [x] Keep the existing free plans and separate web and API links. Allow for startup latency after idle periods.
- [x] Daytime [results](../evals/results/README.md) on clean `ccde6d4` show 32/40 live and 34/40 offline. Separate retries preserve the two provider failures in the original 40.
- [x] The hosted Hinglish rehearsal returned milder vegetarian options, placed one ₹148 simulated order after approval and cancelled it. Remote Inspector CLI checks passed.
- [x] The [live SDK rehearsal](DEMO_SCRIPT.md) verified Groq usage and both Lab boundaries. The simulated ₹2,058 cart required a second decision. The first returned a challenge with empty history. The second produced one tracked and cancelled order.
- [x] The [eight paired dialogues](../evals/rehearsals/README.md) and [six source-case explanations](INTERVIEW_PREPARATION.md#explain-all-six-misses) are ready for review. Keep the original 40-case score separate.
- [ ] Check microphone recognition and playback on the target device using the [walkthrough](DEMO_SCRIPT.md). The automated voice tests use simulated speech.
