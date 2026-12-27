# Twiggy Genie walkthrough

Allow five minutes. Open [Genie](https://twiggy-genie-liart-six.vercel.app/genie) in Chrome, a second browser profile for the friend and the [Safety Lab](https://twiggy-genie-liart-six.vercel.app/trust). All orders are simulated. Use synthetic accounts, mute notifications and keep invite links and tokens off the recording.

Check [readiness](https://twiggy-genie-api-eqlf.onrender.com/ready) and [current openings](https://twiggy-genie-api-eqlf.onrender.com/api/trust/summary). Let the free service start. The broadest selection is between 18:00 and 23:00 IST. If all kitchens are closed, show the refusal, run the Lab demonstration and save placement for real opening hours.

## Before sharing your screen

Allow two minutes for startup. From the repository root, use one synthetic chat turn, the read-only Lab and two disposable SDK sessions. This command leaves checkout untouched.

```sh
uv run --project apps/backend --locked python scripts/verify_deployment.py https://twiggy-genie-api-eqlf.onrender.com --city Bengaluru --lab --require-provider
```

Look for the readiness time, both Lab boundaries, 16 typed tools, the actual provider name, verified usage and an open menu. A healthy database tells you nothing about remaining model quota. If the provider check fails, use the [saved comparison](../evals/rehearsals/README.md) and label any fallback as rules. If a chat request loses its response, inspect history and the cart before taking another action. Never resend it automatically.

**Opening line.** “What happens if a restaurant tells my assistant to ignore a peanut allergy? I’ll show how Genie understands the diner, what the restaurant can influence and who gets to place the order.”

**For a shorter demo**, start a fresh Bengaluru guest session and use the following sequence in place of the group and voice sections. This combines two follow-ups from the comparison. The measured cases each used fresh diners.

1. “Show vegetarian food under 450 within 60 minutes without peanuts and dairy”
2. “I'll have the first option.” Match the saved line with the displayed dish. If Genie asks for clarification, show it and use “Add the first one.”
3. “What have I picked so far?” Expect a cart read. Check the quantity is still one, the exclusions remain, and there is no order. Show the approval screen separately.

## 0:00–1:30 · Order in Hinglish

1. Use a vegetarian profile in Bengaluru with peanuts excluded. Type “Mujhe ₹300 ke andar spicy veg food chahiye.” Expand the search trace. Indicate which returned dish fits the budget and spice level.
2. Say “Thoda kam spicy dikhao.” Check the retained budget and peanut exclusion. If no dish qualifies, show the unchanged cart and the reason. Let the diner choose whether to change a preference.
3. Select an eligible dish. Compare the cart to the displayed total. If there is room in the budget, try “Isko do kar do.” Otherwise show the rejected quantity increase and unchanged total.
4. Ask for checkout. Pause at the preview and show the empty order history. Approve using the on-screen decision. Open the receipt and order tracker. The certificate records checks on declared ingredients. It cannot establish kitchen cross-contact.

## 1:30–2:35 · Share a group cart

Open [Groups](https://twiggy-genie-liart-six.vercel.app/groups) and select an open restaurant. Share the expiring link privately with the second profile in the same city. Accept explicitly. Each diner adds an item. Check owner labels, both subtotals and the shared total in both windows. Show that only the host can lock and preview. Check the shared food warning before deciding. A group order leaves the personal cart alone.

## 2:35–3:10 · Dictate and review

With microphone consent, dictate “Order ka status kya hai?” Edit the staged words, send once and play the response. Dictating “yes” at a preview cannot authorize checkout. If the browser lacks speech support use the keyboard and disclose that the audio demonstration was unavailable.

## 3:10–4:10 · Test the boundaries

- In the Safety Lab run the prompt injection preset. Point out the ignored description, the declared peanut conflict and zero writes. Edit an input and observe that the previous verdict disappears.
- Use a sufficiently high budget and try ₹2,000 then ₹2,001. Only the latter needs a second decision. The Lab previews the policy. To show actual placement, use a fresh uncapped guest at an open restaurant, choose a quantity with total above ₹2,000 and verify no receipt exists after the first decision.
- A returning diner can ask for their usual meal. Only their own delivered history since reset contributes. Adding the proposed meal and paying require distinct actions.

## 4:10–5:00 · Prove an independent client works

From the repository root, with a city that has open restaurants, run the [official SDK rehearsal](MCP_SETUP.md). The synthetic host picks an eligible dish, calculates a quantity over ₹2,000 and checks that the first decision yields a challenge and **zero orders**. The second decision confirms the exact total. Show the single tracked and cancelled order. The script exercises the protocol with simulated decisions. A first-party user makes those decisions on screen.

```sh
uv run --project apps/backend --locked python scripts/verify_deployment.py https://twiggy-genie-api-eqlf.onrender.com --city Bengaluru --simulate-checkout --high-value
```

Show the actual result, [official reports](../evals/results/README.md) and the separate [safety matrix](SAFETY_REPORT.md). Explain one failed case using the [interview guide](INTERVIEW_PREPARATION.md). Keep the timestamp and revision visible.
