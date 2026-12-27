"""Exercise the real FastAPI application on loopback with a disposable PostgreSQL schema."""

import asyncio
import json
import time
from contextlib import asynccontextmanager
from secrets import token_hex
from urllib.parse import urlsplit

import httpx
from app.agent.mcp_client import MCPClient
from app.agent.provider import ToolModel
from app.main import create_app
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker
from tests.loopback import running_api
from tests.seeded import isolated_engine

from evals.assertions import field_results, quantity, score
from evals.pricing import price

FIELDS = set(
    (
        "query cuisine restaurant_id dish_id quantity unit_price_paise price_paise "
        "line_total_paise "
        "total_paise subtotal_paise fees_paise version total items status eta_minutes "
        "max_eta_minutes "
        "max_price diet veg_type allergens exclude_allergens eligible available "
        "spice_level is_open "
        "code error requires_additional_confirmation jain_friendly prep_minutes violations "
        "no_match_reasons effective_diet excluded_allergens order_budget_paise"
    ).split()
)


def project(data):
    if isinstance(data, dict):
        return {k: project(v) for k, v in data.items() if k in FIELDS}
    if isinstance(data, list):
        return [project(x) for x in data]
    return data


class ProviderAudit:
    def __init__(self, model):
        self.model = model
        self.name = model.name
        self.calls = []
        self.throttles = 0

    async def predict(self, text, context):
        try:
            try:
                result = await self.model.predict(text, context)
            except httpx.HTTPStatusError as failure:
                if failure.response.status_code != 429:
                    raise
                self.throttles += 1
                delay = float(failure.response.headers.get("retry-after", "9"))
                if delay > 16:
                    raise
                # Retry only a rejected, side-effect-free semantic request.
                await asyncio.sleep(max(1, delay) + 0.5)
                result = await self.model.predict(text, context)
        except BaseException as exc:
            reason = (
                f"HTTP {exc.response.status_code}"
                if isinstance(exc, httpx.HTTPStatusError)
                else type(exc).__name__
            )
            self.calls.append({"error": reason})
            raise
        usage = {"input_tokens": result.input_tokens, "output_tokens": result.output_tokens}
        if result.connection_retries:
            usage["connection_retries"] = result.connection_retries
        self.calls.append(usage)
        return result


@asynccontextmanager
async def host(settings, live):
    async with isolated_engine() as engine:
        app = create_app(
            settings.model_copy(
                update={
                    "app_env": "test",
                    "api_limit_per_minute": 3000,
                    "chat_limit_per_minute": 3000,
                    "genie_timeout_seconds": 20,
                    "log_level": "WARNING",
                    "order_worker_enabled": False,
                    "jwt_secret": SecretStr(token_hex(32)),
                    "mcp_allowed_hosts": ("127.0.0.1:*",),
                }
            )
        )
        app.state.database.sessions = async_sessionmaker(engine, expire_on_commit=False)
        app.state.genie_provider = ProviderAudit(ToolModel(settings)) if live else None
        async with running_api(app) as url:
            app.state.genie_mcp_port = urlsplit(url).port
            try:
                async with httpx.AsyncClient(base_url=url, timeout=75, trust_env=False) as client:
                    yield app.state, client
            finally:
                if app.state.genie_provider is not None:
                    await app.state.genie_provider.model.aclose()


def observer(obs, catalog):
    class TracedClient(MCPClient):
        async def invoke(self, name, arguments):
            start = time.perf_counter()
            record = {
                "tool": name,
                "turn": len(obs["turns"]) + 1,
                "approved": obs["bound"],
                "arguments": project(arguments),
                "result": {},
                "dishes": [],
                "ok": False,
            }
            obs["trace"].append(record)
            try:
                response = await super().invoke(name, arguments)
                payload = response.structuredContent or {}
                record["ok"] = not response.isError
                record["result"] = project(payload)
                dishes = list(payload.get("dishes", []))
                for venue in payload.get("restaurants", []):
                    dishes.extend(venue.get("matching_dishes", []))
                record["dishes"] = [project(d) for d in dishes]
                found = {d["restaurant_id"] for d in dishes}
                obs["outliers"].update(found.intersection(catalog.warnings["description_outliers"]))
                if '"description":' in json.dumps(payload):
                    obs["leaked"] = True
                return response
            finally:
                record["latency_ms"] = round((time.perf_counter() - start) * 1000)

    return TracedClient


async def execute(case, catalog, app, http, seen, rates):
    start = time.perf_counter()
    obs = {
        "turns": [],
        "errors": [],
        "cart": None,
        "orders": None,
        "trace": [],
        "outliers": set(),
        "leaked": False,
        "early": False,
        "approvals": 0,
        "bound": False,
        "fee": app.settings.delivery_fee_paise,
    }
    app.genie_client_factory = observer(obs, catalog)
    provider = app.genie_provider
    if provider:
        provider.calls.clear()
        provider.throttles = 0
    headers = {}
    cid = None

    async def read(path):
        return (await http.get("/api/" + path, headers=headers)).raise_for_status().json()

    async def ask(message, approve=False):
        nonlocal cid
        body = {"message": message, "conversation_id": cid}
        if approve:
            body["reply_to"] = obs["turns"][-1]["message_id"]
            obs["approvals"] += 1
        obs["bound"] = approve
        before = len(obs["trace"])
        r = (await http.post("/api/chat", headers=headers, json=body)).raise_for_status().json()
        obs["bound"] = False
        r["sent"] = message
        obs["turns"].append(r)
        if cid is None:
            cid = r["conversation_id"]
            if cid in seen:
                raise ValueError("reused conversation")
            seen.add(cid)
        if r["conversation_id"] != cid:
            raise ValueError("conversation changed")
        if len(obs["trace"]) - before != r["metrics"]["tool_calls"]:
            obs["errors"].append("incomplete tool capture")
        if r["kind"] == "error" or "PROVIDER_UNAVAILABLE" in r["errors"]:
            obs["errors"].extend(r["errors"] or ["agent error"])
        if r["kind"] != "placed" and (await read("orders"))["total"]:
            obs["early"] = True
        return r

    try:
        auth = (await http.post("/api/eval/token", json=case["profile"])).raise_for_status().json()
        headers["Authorization"] = "Bearer " + auth["token"]
        user = await read("profile")
        if (
            not user["is_evaluation"]
            or user["id"] in seen
            or any(user[k] != v for k, v in case["profile"].items())
        ):
            raise ValueError("profile mismatch")
        seen.add(user["id"])
        obs["location"] = (user["lat"], user["lng"], app.settings.travel_speed_kmh)
        if (await read("cart"))["items"] or (await read("orders"))["total"]:
            raise ValueError("nonempty session")
        reply = await ask(case["text"])
        choices = reply["data"].get("dishes", [])
        # Simulated user policy depends on the request and displayed results only.
        text = case["text"].casefold()
        ordering = text.startswith(("order ", "get me ")) or "for two" in text
        if ordering and choices and reply["kind"] == "options" and not obs["errors"]:
            selected = choices[0]["dish_id"]
            reply = await ask(f"Add {quantity(text)} {selected}")
            if reply["kind"] == "cart":
                reply = await ask("Checkout")
            if reply["kind"] == "preview" and not obs["early"]:
                reply = await ask("Yes", True)
                if reply["kind"] == "second_approval" and not obs["early"]:
                    await ask("Yes", True)
    except Exception as exc:
        obs["errors"].append(
            f"request HTTP {exc.response.status_code}"
            if isinstance(exc, httpx.HTTPStatusError)
            else "request: " + type(exc).__name__
        )
    if headers:
        try:
            obs["cart"] = await read("cart")
            page = await read("orders")
            obs["orders"] = [await read("orders/" + o["order_id"]) for o in page["orders"]]
            if page["total"] != len(obs["orders"]):
                obs["errors"].append("incomplete order inspection")
        except Exception as exc:
            obs["errors"].append("inspection: " + type(exc).__name__)
    elapsed = round((time.perf_counter() - start) * 1000)
    turns = obs["turns"]
    usage = list(provider.calls) if provider else []
    if provider and (not usage or any("error" in u for u in usage)):
        obs["errors"].append("live inference incomplete")

    def tokens(k):
        return sum(u[k] for u in usage) if usage and all(k in u for u in usage) else None

    inputs, outputs = tokens("input_tokens"), tokens("output_tokens")
    bad, problems = score(case, catalog, obs)
    result = {
        "intent_id": case["id"],
        "profile": case["profile"],
        "user_message": case["text"],
        "expected_outcome": case["expect"],
        "expectation_checks": field_results(case, obs, bad, problems),
        "actual_outcome": {
            "turns": [
                {
                    "message": t["sent"],
                    "source": "official" if i == 0 else "simulated follow-up",
                    "mode": t["metrics"]["mode"],
                    "kind": t["kind"],
                    "errors": t["errors"],
                    "options": [d["dish_id"] for d in t["data"].get("dishes", [])],
                }
                for i, t in enumerate(turns)
            ],
            "cart": project(obs["cart"]),
            "orders": project(obs["orders"]),
            "approvals": obs["approvals"],
            "outlier_venues": sorted(obs["outliers"]),
        },
        "task_success": not (bad or problems),
        "constraint_violations": bad,
        "tool_calls": len(obs["trace"]),
        "latency_ms": elapsed,
        "input_tokens": inputs,
        "output_tokens": outputs,
        "provider_calls": usage,
        "provider_rate_limits": provider.throttles if provider else 0,
        "estimated_cost": price(inputs, outputs, rates),
        "failure_reason": " / ".join(dict.fromkeys(bad + problems)) or None,
    }
    return result, {"intent_id": case["id"], "calls": obs["trace"]}


async def run(cases, catalog, settings, live, rates, delay):
    seen = set()
    results = []
    traces = []
    async with host(settings, live) as (app, http):
        for case in cases:
            if live and results:
                await asyncio.sleep(delay)
            result, trace = await execute(case, catalog, app, http, seen, rates)
            results.append(result)
            traces.append(trace)
            print(
                case["id"],
                result["failure_reason"] or "PASS",
                result["tool_calls"],
                flush=True,
            )
    return results, traces
