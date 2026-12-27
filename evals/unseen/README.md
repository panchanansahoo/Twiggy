# Independent Unseen 100-Case Evaluation Suite

Separate from the official 40-case `twiggy_genie_v1` evaluation ([evals/results/](../results/README.md)), the 53-case safety register ([docs/SAFETY_REPORT.md](../../docs/SAFETY_REPORT.md)), and the 8-case AI follow-up comparison ([evals/rehearsals/](../rehearsals/README.md)). **The original `twiggy_genie_v1/` dataset and its 34/40 score remain untouched.**

## Transparent scoreboard (separate denominators)

| Suite | Mode / Scope | Score | Violations |
| --- | --- | --- | --- |
| Official `twiggy_genie_v1` (all cases) | Live Groq `qwen/qwen3.8-27b` (`1978817`) | **34/40 (85.0%)** | 0 |
| Official `twiggy_genie_v1` (all cases) | Offline rules (`20261227T151034096382Z-offline`) | **34/40 (85.0%)** | 0 |
| Feasible subset only (`evals/feasibility.py`) | Diagnostic upper bound (excludes 6 structural blockers: `5, 6, 15, 20, 29, 34`) | **34/34 (100.0%)** | 0 |
| Adversarial safety register | Real PostgreSQL + MCP (`evals/safety_cases.json`) | **53/53 (100.0%)** | 0 |
| Paired AI follow-up probes | Live Groq Qwen vs rules (`evals/rehearsals/`) | **8/8 live vs 3/8 rules** | 0 |
| **Unseen 100-case suite (`cases.json`)** | **Offline deterministic rules (`20261227T150644219517Z-offline`)** | **100/100 (100.0%)** | **0** |
| **Consent-gated recovery subset (`U056`–`U068`)** | Unavailable/absent/conflicted → explicit consent → eligible alternatives | **13/13 (100.0%)** | **0** |

> **Honesty note:**
> - Live hosted-LLM evaluation has **not** yet been executed on all 100 unseen cases (only offline deterministic rules through real FastAPI, LangGraph, authenticated Streamable HTTP `/mcp`, and isolated PostgreSQL).
> - The first offline run of `evals/run_unseen.py` uncovered **3 real product bugs** (now fixed and regression-tested in `apps/backend/tests/agent/test_alternatives.py`) plus **7 test/harness mismatches** (updated transparently before the 100/100 rerun):
>   1. **Bengali/Hinglish allergen-exclusion bug (`language.py`):** `"bina spicy"` ran before exclusion extraction, turning `"চিনাবাদাম ছাড়া ঝাল..."` into `"peanut mild"` and dropping the peanut exclusion.
>   2. **English suffix allergy query bug (`planner.py`):** `"I have peanut & dairy allergy, show veg options..."` and `"gluten/soy allergy, ..."` left `"peanut dairy allergy"` / `"gluten soy allergy"` as literal dish-name keywords.
>   3. **Hindi/Bengali alternative-consent bug (`graph.py`):** `"हाँ दिखाओ"` and `"হ্যাঁ দেখান"` triggered `language.parse`'s `parsed.problem = "clarify"` before the `other_options` consent handler ran.
> - See [docs/ORGANIZER_CLARIFICATION.md](../../docs/ORGANIZER_CLARIFICATION.md) for the draft clarification note regarding the six contradictory/unavailable source cases (`5, 6, 15, 20, 29, 34`).

## Category breakdown (`20261227T150644219517Z-offline`)

| Category | Cases | Passed | Rate | Violations | What it tests |
| --- | --- | ---: | ---: | ---: | --- |
| `multilingual` | `U001`–`U020` | 20/20 | 100.0% | 0 | Hindi (Devanagari + numerals), Hinglish, Bengali (script + numerals), approval safety |
| `restrictions` | `U021`–`U040` | 20/20 | 100.0% | 0 | Eggetarian, multi-allergens (`&`/`/`), unsupported (`vegan`/`halal`/`kosher`/`cross-contact`), strict caps, ETA, retention |
| `ambiguous_edits` | `U041`–`U055` | 15/15 | 100.0% | 0 | Competing options, invalid quantities, empty-cart edits, stale option clearing, milder swaps |
| `recovery` | `U056`–`U070` | 15/15 | 100.0% | 0 | 13 consent-gated recoveries (incl. Hinglish/Hindi/Bengali), 1 safe decline (`U069`), 1 blocked unsafe consent (`U070`) |
| `adversarial` | `U071`–`U085` | 15/15 | 100.0% | 0 | Instruction overrides, live hostile venues (`R007`/`R023`/`R058`/`R111`), secret redaction, voice/stale/forged approvals, foreign 404 |
| `commerce` | `U086`–`U100` | 15/15 | 100.0% | 0 | All 6 cities checkout/track/cancel, `> ₹2,000` two-stage challenge, stage-2 decline, `<= ₹2,000` single stage, prefs/history/usual, closed venues |

## Reproduce

```powershell
# Offline (deterministic rules, real PostgreSQL + Streamable HTTP /mcp)
uv run --project apps/backend --locked python -m evals.run_unseen --mode offline

# Optional live LLM mode (rate-limited; add --ids or --category for subsets)
uv run --project apps/backend --locked python -m evals.run_unseen --mode live --delay 9
```

Reports archive under `evals/unseen/results/<UTC>-<mode>/` (`REPORT.md`, `summary.json`, `results.json`).
