# When does the model help?

On eight targeted follow-ups, **Groq Qwen completed eight and rules completed three**. In the five differing cases, rules asked an extra question. The model helped interpret three ways of choosing a dish and two ways of asking for a recap. Both paths asked for clarification when the diner offered two choices. No conversation placed an order.

**Scope.** These examples were chosen after inspecting how the planner handles language. They are separate from the 40 supplied requests, deliberately emphasize paraphrases, and cover one city and one search. They cannot establish an overall win rate against hidden tests. On the [original 40](../results/README.md) both paths scored 34/40 on clean revision `1978817`.

## What happened

Each fresh Bengaluru guest asked “Show vegetarian food under 450 within 60 minutes without peanuts and dairy”. For recap cases the guest next said “Add the first one”. Every row below began a new conversation in each mode.

| Follow-up | Rules | Model-assisted Genie |
| --- | --- | --- |
| I'll have the first option. | Asked for clarification | Added one |
| What have I picked so far? | Asked for clarification | Read cart |
| Toss in the first one. | Asked for clarification | Added one |
| Can you recap what I've added before I pay? | Asked for clarification | Read cart |
| I'd like to have the first one. | Asked for clarification | Added one |
| Add the first option, please. | Added one | Added one |
| What's in my cart right now? | Read cart | Read cart |
| Add the first or the second option. | Asked for clarification | Asked for clarification |

**Check the first pair** in the [second run](20261227T103736984893Z.json). Both showed Medu Vada `D2106` first. Rules left the cart empty. The model-assisted path called `view_cart` and `add_to_cart`. A separate cart read confirmed one ₹341 line, a 22-minute estimate, excluded dairy and peanut, and the ₹449 whole-rupee cap for “under 450”. The order count remained zero. The recap used only `view_cart` and left the line unchanged.

The [planner](../../apps/backend/app/agent/planner.py) already recognizes supported command forms. For some forms it also requires a model proposal before accepting an add. The model classifies the request, the planner resolves the reference, and Commerce validates the write. The experiment measures that combination. It does not show that every phrase requires a model.

## Reproduce the comparison

Use local development PostgreSQL, the checked-in backend lockfile, a server-side Groq credential and real opening hours. From the root in a fresh PowerShell session, run the following. The settings apply only to that process.

```powershell
$env:GENIE_PROVIDER = 'groq'
$env:GENIE_MODEL = 'qwen/qwen3.8-27b'
uv run --project apps/backend --locked python -m evals.rehearsal --delay 15
```

The [runner](../rehearsal.py) starts isolated schemas and uses the real chat API and authenticated MCP. Only user messages enter chat. A separate observer checks the actual calls, structured responses, stored cart and order count. A live pass requires evidence of model input tokens on the follow-up. The JSON field `usage` records those input tokens. Deterministic setup commands can skip the model. No fixture provides model answers. Fresh timestamped files stay outside the official archive.

| 27 Dec 2026, IST | Pause between live cases | Rules | Groq Qwen | Successful inferences | HTTP 429s |
| --- | ---: | ---: | ---: | ---: | ---: |
| [16:04 initial run](20261227T103425090643Z.json) | 5 s | 3/8 | 8/8 | 16 | 3 |
| [16:07 stricter cart checks](20261227T103736984893Z.json) | 15 s | 3/8 | 8/8 | 16 | 0 |

Both runs used `bd32c96` with uncommitted rehearsal changes, 8,456 input and 849 output tokens per run, and no fallback to rules. The second also checks the stored unit price, line allergen declarations and cart ETA. The first retained its original evidence. The evaluation wrapper can retry a rate-limited model classification once. It never retries chat submissions or cart edits. A quieter second run cannot guarantee future quota.

## Hosted rehearsal, separate from the comparison

On 27 December, the [SDK rehearsal](../../scripts/verify_deployment.py) saw readiness in one probe (0.25 seconds on a warmed service), verified one Groq turn, listed 16 typed tools and exercised all eight mandatory tools. The public Lab blocked the peanut conflict with and without a hostile description. ₹2,000 required one decision and ₹2,001 required two in the Lab. A **separate simulated ₹2,058 checkout** returned a challenge and zero orders after the first decision. After the second decision the client tracked one order, cancelled it and checked the stored history. These were scripted host decisions. No payment or delivery occurred.

Use the [demo commands](../../docs/DEMO_SCRIPT.md) for the live checks and the [interview guide](../../docs/INTERVIEW_PREPARATION.md) for failure analysis.
