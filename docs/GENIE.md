# Genie chat API · v0.15.0

After a dish or cuisine search with no eligible match, Genie can ask whether to search for other dishes. A plain affirmative reply starts a read-only search. Dietary restrictions, allergens, spending limits, city, delivery time and any same-restaurant constraint still apply. A stale checkout decision cannot authorize this search or an order. A closure-only response explains the hours.

The model adapter caches a title-stripped `Proposal` JSON schema (`577 → 479` bytes, `−17%`) at import, reuses one keep-alive HTTP client per event loop (`follow_redirects=False`, 60 s idle keep-alive), caps output tokens (`512`, `reasoning_effort="low"` on Groq GPT-OSS models), streams upstream responses with an `application/json` content-type check and incremental `64 KiB` cap before JSON parsing, bounds tool arguments (`2,048` chars) and token types strictly, supports optional opt-in ordered failover (`GENIE_FALLBACK_PROVIDERS`) with a per-provider circuit breaker (`3` consecutive availability failures → `30 s` cooldown), uses `json_schema` structured output for `ollama`, and permits one retry for connection establishment failure inside the original turn deadline. Timeouts while reading a response, write failures and HTTP responses do not trigger that retry. This does not retry any user chat POST, MCP call or checkout. Each chat turn reuses one turn-scoped authenticated MCP `ClientSession` lazily over in-process `httpx.ASGITransport` (still passing through `limit_requests`, `correlate`, `AuthenticatedMCP`, `authenticate()`, and all 16 tools; zero-tool turns open no session and standalone callers remain on HTTP loopback), skips redundant `get_menu` rechecks during `preview` when the cart already enforces active temporary diet/allergen constraints with declared allergens, and skips the model call for unambiguous pure commands (such as `Add 2 D0001`, `Checkout`, `Clear my cart`, `Cancel order`, `view cart`, `track order`, `add it`, `remove that`, `double it`, milder swaps, and ordinal picks) as well as deterministic instruction-refusal phrases.

See [voice ordering and multilingual conversation](VOICE.md) for English, Hindi, Hinglish and Bengali support, browser speech input/output, and safety guarantees. Voice transcripts always enter as editable text with `input_mode: "voice"` and cannot approve checkouts or meal additions.

See [meal preferences](PREFERENCES.md) for personalized discovery, history, usual meals, and the v0.17.0 intelligent memory upgrade (cross-chat soft preference notes, silent soft-signal learning with negation/injection guards, confirmation-gated permanent Profile updates via `apply_profile_preference`, recency/weekday/streak ranking with `reasons`, sanitized cross-thread summaries, and optional Pinecone Serverless + NVIDIA NIM semantic recall). A `usual` assistant message accepts a separate `yes` bound by `reply_to` for a cart edit only. A `profile_save` or `forget_all` message requires a separate non-voice `reply_to` confirmation. No offer digest or past receipt is supplied to the planner.

[Safety regressions](SAFETY_REPORT.md) cover compound exclusions, competing references and dropped receipts. Genie retains supported exclusions from lists and suffix phrases such as “peanut and dairy allergy”. An unresolved exclusion blocks ordering. A standalone supported answer can clarify the allergy. A subsequent edit mentioning a different allergen cannot silently resolve it. When a request gives competing item references or quantities, send one unambiguous edit in the next turn.

Use the [standard setup](../README.md#start-with-docker-compose), migrate through `0008` and seed the catalog. Use [Genie](http://127.0.0.1:3000/genie) for the [responsive interface](WEB.md). The [evaluation runner](../README.md#agent-evaluation) uses fresh accounts.

## Provider configuration

Set the following in the ignored root `.env`. Configure one provider key. Do not put credentials in prompts, frontend variables or Git.

| Setting | Meaning |
| --- | --- |
| `GENIE_PROVIDER` | `groq` by default, or `gemini`, `openrouter`, `nvidia`, or local `ollama` |
| `GENIE_FALLBACK_PROVIDERS` | Optional opt-in JSON list of fallback providers (default `[]`; only providers with keys or local `ollama` are enabled) |
| `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, or `NVIDIA_API_KEY` | Server-only credential for the selected hosted provider (`ollama` needs no key) |
| `OLLAMA_BASE_URL` | Loopback-only OpenAI-compatible Ollama base URL, default `http://127.0.0.1:11434/v1` |
| `GENIE_MODEL` | Optional model ID. Defaults are `openai/gpt-oss-120b` (Groq), `gemini-3.5-flash-lite` (Gemini), `openrouter/free` (OpenRouter), `qwen/qwen4-35b-a3b` (NVIDIA), and `qwen3:4b-instruct-2507-q4_K_M` (Ollama). Confirm tool support and available quota for the configured account |
| `GENIE_TOOL_LIMIT` | Maximum MCP attempts per user turn including retries, default 6, range 1–12 |
| `GENIE_TIMEOUT_SECONDS` | Timeout for a model call or single MCP attempt, default 8, range 0.1–20 seconds |
| `GENIE_MCP_PORT` | Native backend port, default 8000. Compose always uses its internal port 8000 |

Run `docker compose up -d --wait --force-recreate backend` after changing provider settings. The [provider adapter](../apps/backend/app/agent/provider.py) uses a single function call over the vendors' compatible chat-completions interfaces. See [Groq tool use](https://console.groq.com/docs/tool-use/overview), [Groq compatibility](https://console.groq.com/docs/openai) and [Gemini compatibility](https://ai.google.dev/gemini-api/docs/openai).

With no key (for hosted providers), the API supports a limited English command grammar and reports `metrics.mode="rules"`. A provider error also returns `PROVIDER_UNAVAILABLE` and uses this grammar. Approval messages bypass the provider and report `deterministic`. Only `groq`, `gemini`, or `openrouter` paired with real usage metrics indicate successful hosted inference; `ollama` indicates local inference. Chat can send the current non-approval message to that provider. Do not enter passwords, tokens, payment details or private address data. Update the default address through the [address API](API.md).

## HTTP contract

Supply a single `Authorization: Bearer <token>` header on each call. An [evaluation token](API.md#evaluation-contract) or account access token works. All calls operate on the authenticated owner. Foreign and missing conversations both return 404. Unauthenticated requests return 401. Additional input keys including owner IDs are rejected.

| Route | Contract |
| --- | --- |
| `POST /api/chat` | Send `message` (1–1500 characters), optional `conversation_id` UUID to continue, `reply_to` UUID for an approval, optional `language` (`auto`, `en`, `hi`, `hinglish`, `bn`), and optional `input_mode` (`text`, `voice`). A missing conversation ID starts a new thread. `input_mode: "voice"` can never submit a checkout or reorder approval |
| `POST /api/chat/stream` | Same input and authentication as chat. [SSE contract](STREAMING.md) with live tool attempts, validated edits and committed reply |
| `GET /api/conversations` | List the owner's threads by latest activity with creation and update timestamps. Default limit 30 |
| `GET /api/conversations/{id}` | Fetch a thread with the latest 100 messages by default. Each page is returned in chronological order and includes the public response data. Use `message_id` for replies. `pending_confirmation` is the current public prompt ID when available. `in_progress` indicates a claimed turn |

The default chat response remains JSON. Send `Accept: application/x-ndjson` for one JSON object per line. A `tool` frame reports a completed MCP attempt with name, outcome and duration. After validation and commit, `delta` lines carry text and `reply` carries the authoritative response. Treat `error` or EOF without a reply as an interrupted turn. Check order history before taking any further action.

Both GETs accept `limit` from 1 to 100 and a nonnegative `offset` from the newest entry. Only send the user's message to chat. Do not echo a full tool result, provider instructions, approval secret or assistant role.

A successful turn returns `conversation_id`, `message_id`, `message`, `intent`, `kind`, `data`, `errors` and `metrics`. HTTP 200 includes conversational clarifications and recoverable errors. Check `kind` and `errors`. Metrics include mode, input and output token counts, model milliseconds, elapsed graph milliseconds and attempted MCP tool calls. A busy thread returns HTTP 409. Fetch history before submitting another decision.

### Example with PowerShell

From the running stack on a private workstation, this creates a fresh synthetic account. A closed city can return a clarification. For the next block, continue using the same token.

```powershell
$base = 'http://127.0.0.1:8000'
$body = '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
$token = (Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType 'application/json' -Body $body).token
$headers = @{Authorization="Bearer $token"}
function Invoke-GenieChat([string]$Message, [string]$Conversation, [string]$ReplyTo) {
    $inputBody = @{message=$Message}
    if ($Conversation) { $inputBody.conversation_id=$Conversation }
    if ($ReplyTo) { $inputBody.reply_to=$ReplyTo }
    Invoke-RestMethod -Method Post -Uri "$base/api/chat" -Headers $headers -ContentType 'application/json; charset=utf-8' -Body ($inputBody | ConvertTo-Json -Compress)
}
$found = Invoke-GenieChat 'Show vegetarian food under 500'
$found.message
$thread = $found.conversation_id
```

After selecting a result, inspect the cart and preview before deciding.

```powershell
if ($found.kind -eq 'options') {
    $cart = Invoke-GenieChat 'Add the first one' $thread
    $cart.message
    if ($cart.kind -eq 'cart') {
        $review = Invoke-GenieChat 'Place the order' $thread
        $review.message
    }
}
```

For a displayed `preview` or `second_approval`, collect a new decision for that message. Run this block once per decision and review each response first.

```powershell
if ($review.kind -in 'preview','second_approval') {
    $decision = Read-Host 'Type yes to approve the displayed total or no to decline'
    $review = Invoke-GenieChat $decision $thread $review.message_id
    $review.message
}
```

When finished, inspect history and end the session.

```powershell
(Invoke-RestMethod "$base/api/conversations/$thread" -Headers $headers).messages | Select-Object role,message
Invoke-RestMethod -Method Post -Uri "$base/api/auth/logout" -Headers $headers | Out-Null
Remove-Variable token,headers
```

## Decisions and recovery

The [LangGraph graph](../apps/backend/app/agent/graph.py) extracts supported restrictions from original text, merges state, checks for ambiguity and dispatches a bounded plan. The model may propose an intent and literal terms. It has no tool for submitting a decision. Search uses structured MCP results with stable IDs. Discovery ranks up to five compatible options by rating, ETA, price and ID. A cheaper refinement prioritizes price. Relative heat filters below the referenced level. Named options, ordinals and references use the conversation's displayed candidates or current cart lines.

- `under ₹300` becomes a hard whole-rupee cap of ₹299. `within ₹300` allows ₹300. Fractional caps round down conservatively to the supported order-budget unit. ETA comparisons use minutes. A generic spicy request uses level 4 and mild uses 1. The English grammar covers common phrases and can miss free-text paraphrases. Confirm safety-critical restrictions in the profile as well.
- The agent passes tighter diet, allergen and budget constraints into cart edits. Before preview it reads the latest cart, checks total and ETA, and rechecks relevant items with `get_menu` for new food restrictions. Commerce enforces its own policies. Clearing a cart preserves order limits. Order-specific food restrictions and budget reset after placement. A new conversation does not empty the user's cart.
- A fresh `preview` displays the lines, fees, final price, destination, warnings and expiry. On a separate message, include `reply_to` equal to the displayed `message_id` and send an exact affirmative such as `Yes.`. This is a public correlation ID. The server keeps the private confirmation and challenge outside the graph state and API results. `No` declines a pending review.
- Above ₹2,000 the first approval returns `second_approval` without creating an order. Display the new prompt and total. Collect another affirmative bound to its **new** message ID. The gate submits the corresponding challenge and exact paise. A clarification reply can request fresh options or a new preview. It can never place an order. An unrelated message retires the previous chat approval. Commerce rejects changed terms at submission.
- Results include `placed`, `declined`, `tracking`, `cart`, `options`, `selection`, `clarification` or `error`. Track or cancel the last order in the same conversation, or give its UUID. Cancellation follows the [lifecycle rules](ORDERS.md). The agent never switches restaurants by clearing a cart on its own.
- Only reads can retry once. Writes never retry automatically. After `OUTCOME_UNKNOWN`, `TURN_TIMEOUT` or a lost response, check [Your orders](http://127.0.0.1:3000/orders) or `GET /api/orders` before starting a new checkout. No payment or real dispatch occurs.

## Verification

From `apps/backend` with local PostgreSQL running, run `uv sync --locked` then `uv run pytest -q tests/agent -m "not live_provider"`. The [conversation tests](../apps/backend/tests/agent/test_chat.py) use a deterministic semantic fixture with real FastAPI, the official SDK, Streamable HTTP and migrated PostgreSQL. The [provider adapter tests](../apps/backend/tests/agent/test_provider.py) use simulated HTTP responses. Neither measures real inference.

Run the opt-in [live test](../apps/backend/tests/agent/test_live.py) with a configured key. It sends a synthetic discovery request to the selected provider, can incur charges and fails if the graph falls back to rules. Without a key it skips.

```powershell
$env:GENIE_LIVE='1'
try { uv run pytest -q tests/agent/test_live.py -rs } finally { Remove-Item Env:GENIE_LIVE }
```

```bash
GENIE_LIVE=1 uv run pytest -q tests/agent/test_live.py -rs
```
