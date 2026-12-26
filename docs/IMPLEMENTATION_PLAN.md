# Implementation plan

v1.0.0 prepares production deployment, hardening, CI/CD, and submission documentation. M6 retains the evaluation minimum in the [source README](../twiggy_genie_v1/README.md). See [requirements](REQUIREMENTS.md) for IDs and open assumptions, and [evaluation](EVALUATION_PLAN.md#verification-catalog) for test definitions.

| Stage | Deliverable | Evidence needed to exit |
| --- | --- | --- |
| Phase 0 · Discovery | Inventory workspace, verify local download and safe extraction, audit schemas and exceptions, map 40 intents, document architecture, contracts and risks | Byte and typed-row comparisons, ID and integrity checks, case coverage, working document links and honest scope report |
| v0.1.0 · Project foundation | uv, FastAPI and Pydantic, PostgreSQL via Compose, SQLAlchemy 2.0, Alembic, operational probes, Next.js status page and initial CI | Configuration, liveness, readiness, browser and build checks in [progress](../PROGRESS.md) |
| v0.2.0 · Database and ingestion | PostgreSQL migration, strict JSON/CSV validation, source archive, atomic repeatable import, statistics and guarded reset | V01, [database integration tests](../apps/backend/tests/test_postgres.py) and [validation report](dataset-validation.json) |
| v0.3.0 · Authentication and user profile | Complete M1 identity, password accounts, protected addresses and evaluation tokens. Establish the shared MCP authentication boundary | [Real PostgreSQL and MCP tests](../apps/backend/tests/identity/test_auth.py) for V02 and applicable V03, V14 and V17 checks |
| v0.4.0 · Discovery | Authenticated restaurant and menu reads, source ID lookups, same-dish filtering, deterministic ETA, ranking and placement opening check | [Discovery tests](../apps/backend/tests/discovery/test_catalog.py) and [database tests](../apps/backend/tests/test_postgres.py) covering applicable V03–V08 and V13 checks |
| v0.5.0 · Cart and policies | T03–T04 in Commerce and MCP, explicit limits, fees, ownership, meal safety and internal approval gate | [Integration tests](../apps/backend/tests/cart/test_cart.py) and [policy tests](../apps/backend/tests/test_guardrails.py). Refused dishes leave lines unchanged. Tighter submitted restrictions can advance the version |
| v0.6.0 · Secure checkout | CO01–CO04, T05–T06 REST and Genie review, immutable snapshots, challenge, retry-safe order transaction | [Real PostgreSQL](../apps/backend/tests/orders/test_orders.py), [browser approval](../apps/web/tests/checkout.spec.ts), V10–V11 |
| v0.7.0 · Order lifecycle and tracking | M3, OL01–OL04, T07–T08 REST, background transitions and live Genie timeline | [Lifecycle](../apps/backend/tests/orders/test_tracking.py), [SSE](../apps/backend/tests/orders/test_events.py) and [browser tests](../apps/web/tests/orders.spec.ts) for V03 and V12 |
| v0.8.0 · Remote MCP | M4, MCP01–MCP04, T01–T08 and four cart edits over authenticated Streamable HTTP at `/mcp` | [Protocol coverage](../apps/backend/tests/mcp/test_protocol.py), [Inspector](MCP_SETUP.md), V03, V13 and V14. Genie agent parity follows in M5 |
| v0.9.0 · Genie agent | GA01–GA04. Authenticated LangGraph MCP client, Groq and Gemini adapters, protected history and trusted approvals | [Chat contract](GENIE.md), [deterministic journeys](../apps/backend/tests/agent/test_chat.py), V03 and V10–V15 |
| v0.10.0 · Responsive web | UX01–UX04. Conversational Next.js UI, guest and account flows, trusted controls and browser coverage in CI | [Web journeys](WEB.md), V03–V15, production build and automated accessibility scans |
| v0.11.0 · Live commerce | ST01–ST04. Turn SSE, real tool activity, cart synchronization, review recovery and order subscriptions | [Streaming and integration evidence](STREAMING.md), V03–V15 and ten isolated production browser journeys |
| v0.12.0 · Local safety regression | SR01–SR04. Seven categories, catalog replay, compound restrictions, edit ambiguity and transaction integrity | [Case results](SAFETY_REPORT.md) from the [pytest runner](../apps/backend/tests/safety/run.py). Live-provider scoring remains separate |
| v0.13.0 · Agent evaluation | M5 live verification and M6 evaluation, EV01–EV04 | [Offline and hosted results](../evals/results/README.md), [CLI](../README.md#agent-evaluation), V16 |
| v0.14.0 · Preference memory | PM01–PM04. Owner-scoped history, saved choices, SQL inference and whole-meal revalidation | [Preference checks](PREFERENCES.md#verify) and browser journey |
| v0.15.0 · Voice and multilingual | VM01–VM04. English, Hindi, Hinglish and Bengali chat, Web Speech push-to-talk and playback, editable staging and button-only checkout approval | [Voice guide](VOICE.md), [multilingual tests](../apps/backend/tests/agent/test_languages.py) and [Playwright voice checks](../apps/web/tests/voice.spec.ts) |
| v0.16.0 · Group ordering | GR01–GR04. Shared carts, expiring invites, participant isolation, SSE sync, shared/personal safety and host checkout with > ₹2,000 challenge | [Group guide](GROUPS.md), [PostgreSQL tests](../apps/backend/tests/groups/test_groups.py) and [Playwright group checks](../apps/web/tests/groups.spec.ts) |
| v1.0.0 · Production & submission | Production Dockerfile, Render/Vercel configs, DB pooling/TLS, standalone worker, error webhook, CI/CD, full docs & verification | [Submission checklist](SUBMISSION_CHECKLIST.md), [known limitations](KNOWN_LIMITATIONS.md) and [progress](../PROGRESS.md) |
| M6 · Assessment | End-to-end runner, redacted results, supplementary safety and concurrency checks, Compose instructions and reproducible CI | V01–V17 as applicable. Run at least 25 source intents end to end, target 40, publish denominators and unresolved cases in the local report. Verify clean setup |

## Prerequisites by milestone

- **M1 handoff** preserves v1 IDs and records supported aliases, token defaults and synthetic locations in the [API reference](API.md).
- **M3 handoff** preserves the [state machine](CHECKOUT.md#confirmation-state-machine) and [order transaction](CHECKOUT.md#transaction-and-retry-guarantees). Use the same policies for all future adapters.
- **M4 handoff** keeps checkout credentials and decisions in trusted host code. Never send them to a model. An arbitrary bearer holder can script both stages. Require a separate trust mechanism before claiming independent human attestation.
- **External hosts** must support bearer headers, structured results and the exact path. Deploy behind TLS and configure Host and Origin allowlists.
- **Before completing M5** extend the existing web shell and ensure provider settings and keys come from the server environment. Use real MCP calls. Keep stored state authoritative when the provider times out.
- **Before M6** agree reporting for unavailable items and unreachable expectations. Keep all original cases and separate supplemental tests. Make no changes to catalog answers to improve scores.

## Risks to manage

| Priority | Risk and consequence | Mitigation and evidence |
| --- | --- | --- |
| Critical | External assistant fabricates consent or omits a stated cap | Independent decision and constraint channels, V08 and V10. Track A07/A09 as unresolved integration questions |
| Critical | Misclassified dish or ignored unknown tag results in unsafe selection | Closed vocabulary, conservative denials and full eligibility grid, V06–V07 |
| Critical | Ownership confusion or races create unauthorized orders | Scope each lookup, version snapshots, atomic commit and real contention tests, V03 and V11 |
| High | Restaurant text steers actions | Exclude descriptions from provider inputs, inspect actual effects for novel and supplied attacks, V13 |
| High | Flag-only versus clock-based availability shifts expected results | Agree A03, inject time in tests, cover overnight hours and mid-checkout closure, V04 |
| High | Missing address or travel model yields an invented ETA | Unknown state and clarification, V05 |
| High | False credit for unreachable intent branches or repeated texts | Preserve source expectations, case evidence, denominators and independent probes, V16 |
| Medium | Provider or client behavior changes between phases | Pin dependencies once selected, snapshot schemas, test the configured provider and independent SDK client, V14–V17 |

## Working agreement

At each authorized boundary, inspect existing changes first. Extend the smallest runnable slice with tests, then run both new and regression checks. Exercise the documented start path and database migration where applicable. Keep a rollback path for schema changes, retain source identifiers and avoid destructive reseeds. Update [README](../README.md), [progress](../PROGRESS.md) and [decision records](../ARCHITECTURE.md#decision-records) with actual outcomes, deviations and remaining work. A plan, a passing unit test or an unavailable integration is insufficient evidence of end-to-end success.
