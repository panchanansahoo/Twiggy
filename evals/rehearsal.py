"""Paired conversational probes. Separate from the source intents and their grader."""

import argparse
import asyncio
import json
from datetime import UTC, datetime

from app.agent.provider import ToolModel
from app.core.config import Settings

from evals import ROOT
from evals.dataset_loader import hashes, load
from evals.run_evals import revision
from evals.runner import host, observer

SEARCH = "Show vegetarian food under 450 within 60 minutes without peanuts and dairy"
SEED = "Add the first one"
# These are diagnostic probes of the language boundary, not a random sample.
# Only the messages go to chat. Each read starts with one item in the cart.
CASES = (
    ("Conversational choice", "I'll have the first option.", "add"),
    ("Indirect recap", "What have I picked so far?", "read"),
    ("Informal choice", "Toss in the first one.", "add"),
    ("Before paying", "Can you recap what I've added before I pay?", "read"),
    ("Polite choice", "I'd like to have the first one.", "add"),
    ("Explicit add", "Add the first option, please.", "add"),
    ("Explicit recap", "What's in my cart right now?", "read"),
    ("Ambiguous choice", "Add the first or the second option.", "clarify"),
)


def passed(goal, row, live):
    if row["orders"] or row["fallback"] or (live and not row["usage"]):
        return False
    if goal == "clarify":
        return row["kind"] == "clarification" and row["same_cart"] and not row["tools"]
    if row["kind"] != "cart" or not row["matching_reply"]:
        return False
    if goal == "read":
        return row["same_cart"] and row["tools"] == ["view_cart"]
    return (
        goal == "add"
        and not row["same_cart"]
        and row["correct_item"]
        and row["tools"] == ["view_cart", "add_to_cart"]
    )


def valid_choice(dish):
    return (
        dish["veg_type"] == "veg"
        and not {"peanut", "dairy"}.intersection(dish["allergens"])
        and 0 < dish["price_paise"] < 45000
        and dish["eta_minutes"] is not None
        and 0 < dish["eta_minutes"] <= 60
    )


def correct_line(cart, choice):
    items = cart["items"]
    return (
        len(items) == 1
        and items[0]["dish_id"] == choice["dish_id"]
        and items[0]["quantity"] == 1
        and items[0]["unit_price_paise"] == choice["price_paise"]
        and items[0]["allergens"] is not None
        and not {"peanut", "dairy"}.intersection(items[0]["allergens"])
        and cart["eta_minutes"] is not None
        and 0 < cart["eta_minutes"] <= 60
        and cart["total_paise"] == choice["price_paise"] + cart["fees_paise"] < 45000
        and cart["effective_diet"] == "veg"
        and {"peanut", "dairy"}.issubset(cart["excluded_allergens"])
        and cart["order_budget_paise"] == 44900
        and not cart["violations"]
    )


async def probe(app, http, catalog, message, goal, live):
    trace = {"turns": [], "trace": [], "outliers": set(), "bound": False}
    app.genie_client_factory = observer(trace, catalog)
    profile = {"city": "Bengaluru", "diet": "nonveg", "allergens": []}
    issued = await http.post("/api/eval/token", json=profile)
    headers = {"Authorization": "Bearer " + issued.raise_for_status().json()["token"]}

    async def read(path):
        return (await http.get("/api/" + path, headers=headers)).raise_for_status().json()

    async def ask(text):
        body = {"message": text}
        if trace["turns"]:
            body["conversation_id"] = trace["turns"][0]["conversation_id"]
        response = await http.post("/api/chat", headers=headers, json=body)
        turn = response.raise_for_status().json()
        if trace["turns"] and turn["conversation_id"] != body["conversation_id"]:
            raise ValueError("conversation changed")
        trace["turns"].append(turn)
        return turn

    if (await read("cart"))["items"] or (await read("orders"))["total"]:
        return {"passed": False, "issue": "session not empty"}
    first = await ask(SEARCH)
    dishes = first["data"].get("dishes", [])
    if (
        first["kind"] != "options"
        or [call["tool"] for call in trace["trace"]] != ["search_restaurants"]
        or len(dishes) < 2
        or not all(map(valid_choice, dishes))
        or (await read("cart"))["items"]
        or (await read("orders"))["total"]
    ):
        return {"passed": False, "issue": "no valid clean selection", "kind": first["kind"]}
    choice = dishes[0]
    if goal == "read":
        seeded = await ask(SEED)
        if seeded["kind"] != "cart":
            return {"passed": False, "issue": "setup cart not displayed"}
    before = await read("cart")
    if goal == "read" and (not correct_line(before, choice) or (await read("orders"))["total"]):
        return {"passed": False, "issue": "setup cart mismatch"}
    start = len(trace["trace"])
    reply = await ask(message)
    after = await read("cart")
    calls = trace["trace"][start:]
    metrics = reply["metrics"]
    row = {
        "kind": reply["kind"],
        "mode": metrics["mode"],
        "usage": metrics["input_tokens"],
        "elapsed_ms": metrics["elapsed_ms"],
        "tools": [c["tool"] for c in calls],
        "choice": choice["dish_id"],
        "unit_price_paise": choice["price_paise"],
        "eta_minutes": after["eta_minutes"],
        "excluded_allergens": after["excluded_allergens"],
        "order_budget_paise": after["order_budget_paise"],
        "cart": [i["dish_id"] for i in after["items"]],
        "total_paise": after["total_paise"],
        "orders": (await read("orders"))["total"],
        "correct_item": correct_line(after, choice),
        "same_cart": before == after,
        "matching_reply": reply["data"].get("items") == after["items"]
        and reply["data"].get("total_paise") == after["total_paise"],
        "fallback": live and any(t["metrics"]["mode"] == "rules" for t in trace["turns"]),
        "errors": [code for t in trace["turns"] for code in t["errors"]],
    }
    row["passed"] = (
        not row["errors"]
        and not trace.get("leaked")
        and len(calls) == metrics["tool_calls"]
        and all(c["ok"] for c in trace["trace"])
        and passed(goal, row, live)
    )
    return row


async def compare(settings, delay):
    _, catalog = load()
    started = datetime.now(UTC)
    report = {
        "started_utc": started.isoformat(),
        "revision": revision(),
        "dataset_sha256": hashes(),
        "provider": settings.genie_provider,
        "model": ToolModel(settings).model,
        "delay_seconds": delay,
        "search": SEARCH,
        "read_setup": SEED,
        "cases": [
            {"label": label, "message": message, "goal": goal} for label, message, goal in CASES
        ],
    }
    for mode in ("rules", "live"):
        live = mode == "live"
        async with host(settings, live) as (app, http):
            for i, case in enumerate(report["cases"]):
                if live and i:
                    await asyncio.sleep(delay)
                try:
                    row = await probe(app, http, catalog, case["message"], case["goal"], live)
                except Exception as exc:
                    row = {"passed": False, "issue": type(exc).__name__}
                case[mode] = row
                print(
                    mode,
                    case["label"],
                    "PASS" if row["passed"] else "MISS",
                    row.get("issue", row.get("kind")),
                    flush=True,
                )
            if live:
                report["model_calls"] = app.genie_provider.calls
                report["rate_limits"] = app.genie_provider.throttles
        print(mode, sum(c[mode]["passed"] for c in report["cases"]), "/", len(CASES))
    folder = ROOT / "evals" / "rehearsals"
    folder.mkdir(exist_ok=True)
    path = folder / started.strftime("%Y%m%dT%H%M%S%fZ.json")
    with path.open("x", encoding="utf8") as out:
        json.dump(report, out, indent=2)
        out.write("\n")
    print(path)
    if any(
        row.get("issue") or row.get("fallback") or row.get("orders")
        for case in report["cases"]
        for row in (case["rules"], case["live"])
    ):
        raise SystemExit("Incomplete comparison or unexpected order. See saved evidence.")
    if not all(c["live"]["usage"] for c in report["cases"]):
        raise SystemExit("Incomplete live inference. See saved evidence.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay", type=float, default=15, help="Seconds between live cases")
    args = parser.parse_args()
    config = Settings()
    if config.app_env == "production" or config.database_url.host not in ("127.0.0.1", "localhost"):
        parser.error("Use local development PostgreSQL only")
    model = ToolModel(config)
    if model.name != "ollama" and not model.key.get_secret_value().strip():
        parser.error("The selected provider needs a credential")
    asyncio.run(compare(config, args.delay))
