# Assessment submission checklist · v1.0.0

Status is recorded honestly against verified evidence in this workspace. Unchecked items require user credentials, external cloud provisioning, or organizer confirmation.

## Public contract & core features

- [x] `POST /api/eval/token` returns `{"token":"..."}` and creates a fresh isolated user per valid request.
- [x] Authenticated remote Streamable HTTP MCP server at exact `/mcp` path (no redirect, no HTML login page).
- [x] All 8 mandatory MCP tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) plus 4 cart edits, 3 preference/history reads, and 1 atomic meal add (16 tools total).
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

## Pending manual / external actions

- [ ] **Confirm repository visibility & unlock timestamp:** Verify in GitHub settings that `panchanansahoo/Twiggy` is **public** and was created after the assessment unlock time.
- [ ] **Verify dataset redistribution permissions:** `twiggy_genie_v1/README.md` does not include an explicit open-source redistribution license. Confirm with India AI Open organizers whether raw snapshot files may remain in a public repository; if not, remove `twiggy_genie_v1/` from Git history and direct evaluators to supply their own copy via `scripts/ingest_dataset.py --source <path>`.
- [ ] **Provision managed PostgreSQL** (Supabase or Neon) and set `POSTGRES_URL` + `DB_SSL_MODE=require`.
- [ ] **Deploy backend + MCP** to Render (using `render.yaml`) or Railway on a **persistent** plan (avoid sleeping free tiers for evaluator access), run `alembic upgrade head` and `python scripts/ingest_dataset.py`, and set `CORS_ORIGINS`, `MCP_ALLOWED_HOSTS`, `JWT_SECRET`, and optional `GROQ_API_KEY` / `GEMINI_API_KEY`.
- [ ] **Deploy frontend** to Vercel (`apps/web` root directory with `NEXT_PUBLIC_API_BASE_URL` pointing to the deployed HTTPS backend URL).
- [ ] **Verify deployed external MCP endpoint:** Run an external MCP client (Inspector or Python SDK) against `https://<backend-host>/mcp` confirming no redirects, no HTML login pages, valid token issuance via `POST /api/eval/token`, and end-to-end checkout/tracking.
- [ ] **Re-run live hosted LLM evaluation on v1.0.0** (the archived `34/40` Groq live run in `evals/results/` was executed at v0.13.0 using `openai/gpt-oss-20b`).
- [ ] **Record demo video** following [DEMO_SCRIPT.md](DEMO_SCRIPT.md) and add final live demo URLs to `README.md`.
