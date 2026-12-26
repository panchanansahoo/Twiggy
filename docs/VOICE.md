# Voice ordering and multilingual conversation · v0.15.0

[Genie](http://127.0.0.1:3000/genie) supports **English**, **Hindi**, **Hinglish**, and **Bengali** (where supported by the browser or operating system speech engine) through the same authenticated chat endpoint (`POST /api/chat/stream` and `POST /api/chat`), LangGraph graph, and 16 MCP tools. There is no separate ordering implementation for voice users.

## Supported languages and browsers

Voice input uses the browser's Web Speech API (`SpeechRecognition` or `webkitSpeechRecognition`) in a secure context (`https://` or loopback `http://127.0.0.1` / `localhost`). Voice output uses `window.speechSynthesis` and `SpeechSynthesisUtterance`. No audio recordings are captured, uploaded, or stored by Twiggy Genie.

| Language | Selector value | Speech locale | Text chat & replies | Voice input (STT) | Voice output (TTS) |
| --- | --- | --- | --- | --- | --- |
| Auto (default) | `auto` | `en-IN` mic; reply locale detected from server | Yes | Follows `en-IN` | Uses detected reply language (`en-IN`, `hi-IN`, `bn-IN`) |
| English | `en` | `en-IN` | Yes | Supported where browser STT supports `en-IN` | Requires an installed `en-IN` or `en*` voice |
| Hindi (हिन्दी) | `hi` | `hi-IN` | Yes | Supported where browser STT supports `hi-IN` | Requires an installed `hi-IN` or `hi*` voice |
| Hinglish | `hinglish` | `hi-IN` | Yes | Uses `hi-IN` recognition; mixed-script text stays editable | Uses `hi-IN` or `hi*` voice when installed |
| Bengali (বাংলা) | `bn` | `bn-IN` | Yes | Best-effort; depends on browser/OS provider support for `bn-IN` | Requires an installed `bn-IN` or `bn*` voice |

### Browser support matrix

| Browser | Voice input (`SpeechRecognition`) | Voice output (`speechSynthesis`) | Notes |
| --- | --- | --- | --- |
| Google Chrome (desktop & Android) | Supported (`SpeechRecognition` / `webkitSpeechRecognition`) | Supported | Uses browser vendor speech service when recognizing speech; voice packs vary by OS. `en-IN`, `hi-IN`, and `bn-IN` are sent as BCP-47 hints |
| Microsoft Edge (desktop) | Supported (`webkitSpeechRecognition`) | Supported | Speech recognition availability depends on OS/browser policy and network connectivity |
| Apple Safari (macOS / iOS) | Partial (`webkitSpeechRecognition`) | Supported | Recognition depends on macOS/iOS Dictation settings; installed Indic voices vary by OS version |
| Mozilla Firefox (desktop & Android) | Unsupported by default | Supported | Mic button is disabled automatically with a text fallback notice; playback depends on OS voices |
| Non-secure HTTP origins | Disabled (`window.isSecureContext === false`) | Supported | Browsers and Genie restrict microphone access to HTTPS or loopback origins |

If no voice matches the requested locale (when `speechSynthesis.getVoices()` returns a non-empty list without an exact or two-letter prefix match), Genie shows a notice instead of speaking with the wrong language. Catalog names and restaurant titles are never machine-translated; only trusted reply templates, labels, and prompts are localized.

> **Privacy note:** Twiggy Genie never calls `MediaRecorder`, never retains raw audio blobs, and never stores recordings in PostgreSQL, browser storage, or logs. Only the edited transcript text you choose to send is submitted to chat. Note that browser-provided `SpeechRecognition` implementations (for example in Chrome or Edge) may stream audio to the browser vendor's speech service under that vendor's privacy terms.

## Voice input controls

- **Push-to-talk:** Tap the microphone button to start and tap again to stop, or press and hold for at least 400 ms and release to stop. Keyboard activation (`Enter` / `Space`) toggles start and stop.
- **Permission and error handling:** Handles `not-allowed`, `service-not-allowed`, `audio-capture`, `language-not-supported`, `network`, and `no-speech` with clear notices and immediate fallback to typing.
- **Listening indicator:** Announces `Requesting microphone…`, `Listening…`, and `Finishing…` in a `role="status"` region alongside interim speech text.
- **Editable transcription:** Final speech is appended to the **Message Genie** box and is **never auto-submitted**. You can edit amounts, exclusions, dish names, and quantities before pressing Send. When the browser reports confidence below `0.75` (`0 < confidence < 0.75`), sending is paused until you edit the transcript or click **I checked the transcript**.
- **Stop and cancel:** Stopping finalizes the transcript into the draft (with a 5-second safety timeout). **Cancel recording** (`X`), `Escape`, or hiding the tab aborts capture without modifying the existing draft.
- **Listening timeout:** Active recognition aborts automatically after 45 seconds.
- **Unsupported browsers:** The mic button is disabled and the text composer stays fully usable.

## Voice output controls

- **Language selector:** `Auto · EN mic`, `English`, `हिन्दी`, `Hinglish`, and `বাংলা`. Disabled while recording or during an active turn.
- **Voice toggle:** **Voice on / Voice off · Read new replies aloud** (`aria-pressed`) automatically speaks newly committed replies when playback is available and no recording is active.
- **Per-reply controls:** **Play response**, **Pause response** / **Resume response**, and **Stop response** on the latest assistant message when `speechSynthesis` is supported.
- **No overlap:** Starting recording stops playback; hiding the tab, pressing `Escape`, or unmounting cancels audio cleanly.

## Supported Hinglish examples

[Normalizer](../apps/backend/app/agent/language.py) maps supported English, Hindi (Devanagari), Hinglish, and Bengali phrases into the existing [deterministic parser](../apps/backend/app/agent/constraints.py) and [planner](../apps/backend/app/agent/planner.py) before tool execution.

| Example | Behavior |
| --- | --- |
| `Mujhe ₹300 ke andar spicy veg food chahiye.` | Sets `diet=veg`, `max_price=300`, `spice_level=4` and searches compatible open dishes via MCP |
| `Peanut bilkul nahi hona chahiye.` | Persists `peanut` exclusion for the conversation; subsequent `add D0010` fails with `ALLERGEN_CONFLICT` |
| `Isko do kar do.` | Maps to `make it 2` and updates the referenced cart item quantity to 2 |
| `Thoda kam spicy dikhao.` | Filters strictly below the previous/referenced spice level (`max_spice`) |
| `30 minute ke andar delivery chahiye.` | Sets `max_eta_minutes=30` and returns only dishes arriving within 30 minutes |
| `Paneer hata ke kuch aur add karo.` | Refuses to guess a replacement and asks `Iski jagah kya add karun?` without calling write tools |
| `Order ka status kya hai?` | Routes to `track` and returns the latest owned order status (or asks for the order ID if none exists) |

## Safety guarantees

- **Monetary extraction:** Supports ASCII and Indic digits (Devanagari and Bengali via `unicodedata.decimal`), `sau`/`hazaar` combinations (`teen sau` → `300`, `দুই হাজার` → `2000`), decimals rounded down conservatively (`₹300.50` → `300`), and strict vs inclusive wording (`300 rupaye se kam` → `299`, `₹300 ke andar` → `300`). Ambiguous ranges (`₹300 ya ₹500`, malformed separators like `₹3,0`) trigger a budget clarification and block ordering until resolved.
- **Negation preservation:** Negative commands (`isko add mat karo`, `इसे मत हटाओ`, `D0005 add na karo`, `অর্ডার করো না`) never execute mutations and ask for clarification instead.
- **Allergens and dietary restrictions:** Compound exclusions (`Peanut aur gluten bilkul nahi chahiye`) persist all recognized allergens across turns. Unknown exclusions fail closed as unresolved allergens until clarified.
- **Visible cart preview and explicit approval:** Ordering still requires `preview_order` showing items, fees, total, address, warnings, and expiry, followed by a separate confirmation bound to the displayed `message_id`.
- **High-value approval:** Totals strictly above ₹2,000 require a second distinct confirmation step bound to the new challenge prompt ID.
- **No voice checkout approval:** Any request with `input_mode: "voice"` never sends `reply_to` from the UI and is rejected as a checkout or meal-add decision in both [`Incoming.decision`](../apps/backend/app/agent/confirmation.py) and [`understand()`](../apps/backend/app/agent/graph.py). Spoken or edited-from-voice affirmatives (`yes`, `confirm`, `approve`, `haan`, `हाँ`, `हां`, `হ্যাঁ`, `জি হ্যাঁ`, etc.) return a clarification asking the user to use the confirmation button. Unrelated background speech can never place an order.
- **No audio retention:** No recordings are persisted on client or server by default.

## Verification

Backend multilingual and safety tests run against real FastAPI, LangGraph, the official MCP SDK, and isolated PostgreSQL schemas:

```powershell
Set-Location apps/backend
uv run pytest -q tests/agent/test_languages.py tests/agent/test_search_language.py tests/agent/test_safety.py tests/agent/test_chat.py
```

Browser voice UI tests run with Playwright against controlled Web Speech API events while keeping the real session proxy and SSE stream active:

```powershell
Set-Location apps/web
$env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:3000"
$env:PLAYWRIGHT_CHANNEL = "chrome"
npx.cmd playwright test tests/voice.spec.ts
```

Note that Playwright verifies UI states, push-to-talk, tap/hold release, cancellation, editing, permission denial, unsupported-browser fallback, and playback controls using synthetic browser speech events—it does not test physical microphones or vendor cloud STT accuracy.
