"""One bounded graph invocation per authenticated user turn."""

import asyncio
import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from time import monotonic
from typing import Any, Protocol, TypedDict
from uuid import UUID

import httpx
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from app.agent import (
    actions,
    clarification,
    constraints,
    language,
    localized,
    memory_parser,
    personalization,
    planner,
    prompts,
    streaming,
)
from app.agent.clarification import Ask
from app.agent.confirmation import Approval, Incoming, Vault
from app.agent.provider import CircuitOpenError, Proposal, Provider
from app.agent.state import (
    Choice,
    Memory,
    Metrics,
    PendingForgetAll,
    PendingProfileUpdate,
    Reply,
)
from app.agent.tool_executor import Executor, Failure
from app.core.observability import logger
from app.guardrails import diet
from app.schemas.memory import ForgetInput, MemoryQuery
from app.schemas.orders import Challenge, Declined, Receipt


@dataclass(repr=False)
class Turn:
    incoming: Incoming
    response_id: UUID
    vault: Vault
    tools: Executor
    provider: Provider | None
    metrics: Metrics

    text: str = ""


_ALT_YES = re.compile(
    r"yes(?:,? (?:please|show (?:me )?(?:alternatives|other (?:options|dishes))))?|"
    r"show (?:me )?(?:alternatives|other (?:options|dishes))|"
    r"other (?:options|dishes)|alternatives|sure(?:,? please)?|ok(?:ay)?|"
    r"हाँ|हां|हाँ दिखाओ|हां दिखाओ|haan|haan dikhao|ha dikhao|হ্যাঁ|জি হ্যাঁ|হ্যাঁ দেখান"
)
_ALT_NO = re.compile(r"no(?:,? (?:thanks|thank you))?|nahi|nahin|नहीं|না|skip|never ?mind")
_ALT_AMBIGUOUS = re.compile(r"^(?:maybe|perhaps|yes\b|haan\b|sure\b|ok\b|okay\b|हाँ|हां|হ্যাঁ)")


class State(TypedDict, total=False):
    memory: Memory
    proposal: Proposal | None
    evidence: constraints.Evidence
    candidates: list[Choice]
    broadened: bool
    route: str
    kind: str
    message: str
    data: dict[str, Any]


Node = Callable[[State, Runtime[Turn]], Awaitable[State]]


class Step(Protocol):
    def __call__(self, state: State, *, runtime: Runtime[Turn]) -> Awaitable[State]: ...


def guarded(node: Node) -> Step:
    async def run(state: State, *, runtime: Runtime[Turn]) -> State:
        try:
            return await node(state, runtime)
        except Ask as ask:
            m = state["memory"]
            runtime.context.vault.reset(m)
            m.pending_clarification = ask.action
            return State(memory=m, route="respond", kind="clarification", message=ask.question)
        except Failure as exc:
            state["memory"].errors.append(exc.code)
            return State(memory=state["memory"], route="recover")

    return run


async def understand(s: State, runtime: Runtime[Turn]) -> State:
    t = runtime.context
    m = s["memory"]
    m.tool_call_count = 0
    m.errors = []
    proposal = None
    parsed = language.parse(t.incoming.text, t.incoming.language, m.language)
    m.language = parsed.language
    t.text = parsed.text
    # A reviewed transcript can request a preview or soft note, never approve
    # checkout, meal additions, permanent Profile updates, or full memory wipes.
    if t.incoming.input_mode == "voice" and (
        t.incoming.reply_to
        or Incoming(
            t.incoming.owner,
            t.incoming.conversation,
            t.incoming.text,
            t.incoming.reply_to,
            "text",
        ).decision
        == "approve"
    ):
        m.pending_meal = None
        m.pending_profile_update = None
        m.pending_forget_all = None
        m.detected_intent = "clarify"
        raise Ask("Please request a new review and use its confirmation button.")
    if m.pending_profile_update:
        pending_prof = m.pending_profile_update
        m.pending_profile_update = None
        if t.incoming.decision:
            t.vault.reset(m)
            m.pending_clarification = None
            if t.incoming.decision == "decline":
                return State(
                    memory=m,
                    route="respond",
                    kind="declined",
                    message="Kept your current Profile unchanged.",
                )
            if t.incoming.reply_to != pending_prof.message_id:
                raise Ask("Please repeat which Profile setting you want to save.")
            m.detected_intent = "profile_update"
            saved = await t.tools.apply_profile_preference(pending_prof.update)
            parts = []
            if saved.changed_fields:
                parts.append(
                    "Updated Profile: "
                    + ", ".join(saved.changed_fields)
                    + f" (diet {saved.diet}, city {saved.city}"
                    + (f", budget ₹{saved.budget:,}" if saved.budget is not None else "")
                    + (
                        f", allergens {', '.join(saved.allergens)}"
                        if saved.allergens
                        else ", no allergens"
                    )
                    + ")."
                )
            else:
                parts.append("Your Profile already matched those settings.")
            return State(
                memory=m,
                route="respond",
                kind="profile_updated",
                data=saved.model_dump(mode="json"),
                message=" ".join(parts),
            )
    if m.pending_forget_all:
        pending_wipe = m.pending_forget_all
        m.pending_forget_all = None
        if t.incoming.decision:
            t.vault.reset(m)
            m.pending_clarification = None
            if t.incoming.decision == "decline":
                return State(
                    memory=m,
                    route="respond",
                    kind="declined",
                    message="Kept your saved memories.",
                )
            if t.incoming.reply_to != pending_wipe.message_id:
                raise Ask("Please confirm again if you want to erase all saved memories.")
            m.detected_intent = "forget_all"
            wiped = await t.tools.clear_all_memories()
            m.pending_meal = None
            m.candidate_dishes = []
            m.preferred_cuisine = None
            m.preferred_spice_level = None
            return State(
                memory=m,
                route="respond",
                kind="memory_cleared",
                data={"deleted_count": wiped.deleted_count},
                message="Cleared your saved memories and chat summaries. "
                "Your Profile settings and receipts remain intact.",
            )
    if m.pending_clarification == "other_options":
        raw_reply = unicodedata.normalize("NFC", t.incoming.text.strip().casefold().rstrip(".!।"))
        if _ALT_NO.fullmatch(raw_reply) and not t.incoming.reply_to:
            t.vault.reset(m)
            m.pending_clarification = None
            m.pending_quantity = None
            m.detected_intent = "clarify"
            return State(
                memory=m, route="respond", kind="declined", message="I left your cart unchanged."
            )
        # Only a plain search-only reply can broaden a search. Never repurpose a
        # checkout button, stale message or placement instruction as consent.
        if _ALT_YES.fullmatch(raw_reply) and not t.incoming.reply_to:
            t.vault.reset(m)
            m.pending_clarification = None
            m.pending_quantity = None
            m.active_constraints.query = None
            m.preferred_cuisine = None
            m.detected_intent = "search"
            return State(memory=m, broadened=True, route="clarify")
        if t.incoming.decision or _ALT_AMBIGUOUS.match(raw_reply):
            t.vault.reset(m)
            m.pending_clarification = None
            m.pending_quantity = None
            raise Ask("What would you like to do next?")
    if parsed.problem:
        m.pending_meal = None
        m.detected_intent = "clarify"
        constraints.merge(m, t.text)
        if parsed.problem in {"allergen", "budget"}:
            m.active_constraints.unresolved.add(parsed.problem)
        clarification.check(m)
        if parsed.problem == "replacement":
            raise Ask("Which dish should replace it?")
        raise Ask("What would you like to do next?")
    if m.pending_meal:
        pending = m.pending_meal
        m.pending_meal = None
        if t.incoming.decision:
            t.vault.reset(m)
            m.pending_clarification = None
            if t.incoming.decision == "decline":
                return State(
                    memory=m,
                    route="respond",
                    kind="declined",
                    message="I left your cart unchanged.",
                )
            if t.incoming.reply_to != pending.message_id or t.text.rstrip(".!") not in {
                "yes",
                "yes please",
                "yes, please",
            }:
                raise Ask("Would you like me to check your usual again?")
            m.detected_intent = "add_usual"
            clarification.check(m)
            view = await t.tools.accept_meal(pending.request)
            m.cart_snapshot = view
            m.selected_restaurant = view.restaurant_id
            return State(
                memory=m,
                route="respond",
                kind="cart",
                data=view.model_dump(mode="json"),
                message="\n".join(streaming.lines(view)),
            )
    # An approval is never inferred by the model. Any unrelated turn retires the old prompt.
    if t.incoming.decision == "approve" and m.pending_clarification in {"fresh", "cheaper"}:
        # A yes to a clarification can only read options or issue a new review.
        if m.pending_clarification == "cheaper":
            constraints.merge(m, "cheaper")
            m.detected_intent = "search"
        else:
            m.detected_intent = "preview"
        return State(memory=m, route="clarify")
    if t.incoming.decision:
        m.detected_intent = "confirm" if t.incoming.decision == "approve" else "reject"
        if not m.pending_confirmation or m.pending_clarification:
            raise Ask("What would you like to do next?")
        return State(memory=m, route="checkout")
    t.vault.reset(m)
    if t.incoming.text == "[credential removed]":
        raise Failure("SENSITIVE_INPUT")
    mem_cmd = memory_parser.detect_command(t.incoming.text, conversation_id=m.conversation_id)
    if mem_cmd is not None:
        t.metrics.mode = "deterministic"
        m.detected_intent = mem_cmd.kind
        m.pending_meal = None
        if mem_cmd.kind == "forget_all":
            m.pending_forget_all = PendingForgetAll(message_id=t.response_id)
            m.pending_clarification = "forget_all"
            return State(
                memory=m,
                route="respond",
                kind="forget_all",
                message="Erase all remembered notes, auto-learned signals, and chat summaries? "
                "Your Profile safety settings and order receipts will stay.",
                data={"action": "forget_all"},
            )
        if mem_cmd.kind == "remember_profile" and mem_cmd.profile_update is not None:
            upd = mem_cmd.profile_update
            # Immediately tighten current-turn constraints (never silently loosen).
            if not upd.remove_allergens and not upd.clear_budget:
                constraints.merge(m, t.text)
            m.pending_profile_update = PendingProfileUpdate(message_id=t.response_id, update=upd)
            m.pending_clarification = "profile_save"
            desc = []
            if upd.diet:
                desc.append(f"diet → {upd.diet}")
            if upd.add_allergens:
                desc.append(f"add allergens → {', '.join(upd.add_allergens)}")
            if upd.remove_allergens:
                desc.append(f"remove allergens → {', '.join(upd.remove_allergens)}")
            if upd.clear_budget:
                desc.append("clear budget")
            elif upd.budget is not None:
                desc.append(f"budget → ₹{upd.budget:,}")
            if upd.city:
                desc.append(f"city → {upd.city}")
            summary = "; ".join(desc)
            warn = (
                "Warning: this may loosen your permanent safety settings. "
                if upd.loosens_safety
                else ""
            )
            return State(
                memory=m,
                route="respond",
                kind="profile_save",
                message=f"{warn}Save to your permanent Profile ({summary})?",
                data={"profile_update": upd.model_dump(mode="json")},
            )
        if mem_cmd.kind == "remember_soft" and mem_cmd.remember is not None:
            saved_mem = await t.tools.remember_memory(mem_cmd.remember)
            return State(
                memory=m,
                route="respond",
                kind="memory_saved",
                message=f"Saved to memory: {streaming.clean_display(saved_mem.display_text)}.",
                data={"memory": saved_mem.model_dump(mode="json")},
            )
        if mem_cmd.kind == "forget":
            forgotten = await t.tools.forget_memory(ForgetInput(query=mem_cmd.query))
            if forgotten.ambiguous_matches:
                lines = [
                    f"{i}. {streaming.clean_display(item.display_text)}"
                    for i, item in enumerate(forgotten.ambiguous_matches, 1)
                ]
                raise Ask("Which memory should I forget?\n" + "\n".join(lines), "forget")
            if forgotten.deleted_count == 0:
                return State(
                    memory=m,
                    route="respond",
                    kind="memory_deleted",
                    message=f"I couldn't find a saved memory matching “{mem_cmd.query}”.",
                    data=forgotten.model_dump(mode="json"),
                )
            removed = ", ".join(streaming.clean_display(x) for x in forgotten.deleted_texts)
            return State(
                memory=m,
                route="respond",
                kind="memory_deleted",
                message=f"Forgot: {removed}.",
                data=forgotten.model_dump(mode="json"),
            )
        if mem_cmd.kind == "recall":
            recalled = await t.tools.recall_memories(
                MemoryQuery(query=mem_cmd.query or None, limit=12)
            )
            sections: list[str] = []
            if recalled.memories:
                sections.append(
                    "Remembered preferences:\n"
                    + "\n".join(
                        f"- {streaming.clean_display(item.display_text)}"
                        + (" (auto-learned)" if item.source == "inferred" else "")
                        for item in recalled.memories
                    )
                )
            if recalled.summaries:
                sections.append(
                    "Recent chats:\n"
                    + "\n".join(
                        f"- {streaming.clean_display(s.title)}: "
                        f"{streaming.clean_display(s.summary_text)}"
                        for s in recalled.summaries[:3]
                    )
                )
            body_text = (
                "\n\n".join(sections)
                if sections
                else "I don't have any saved notes or prior chat summaries yet."
            )
            return State(
                memory=m,
                route="respond",
                kind="memories",
                message=body_text,
                data=recalled.model_dump(mode="json"),
            )
    if (
        t.provider
        and not planner.is_blocked_instruction(t.text)
        and not planner.is_direct_command(m, t.text)
    ):
        started = monotonic()
        t.metrics.mode = t.provider.name
        try:
            async with asyncio.timeout(t.tools.client.timeout):
                prediction = await t.provider.predict(
                    t.incoming.text,
                    prompts.context(
                        len(m.candidate_dishes),
                        len(m.cart_snapshot.items) if m.cart_snapshot else 0,
                        bool(m.pending_clarification),
                    ),
                )
            t.metrics.mode = prediction.provider or t.provider.name
            t.metrics.input_tokens = prediction.input_tokens
            t.metrics.output_tokens = prediction.output_tokens
            proposal = prediction.proposal
        except Exception as exc:
            extra: dict[str, object] = {
                "provider": t.provider.name,
                "error_type": type(exc).__name__,
                "circuit_open": isinstance(exc, CircuitOpenError),
            }
            if isinstance(exc, httpx.HTTPStatusError):
                extra["status"] = exc.response.status_code
            logger.warning("genie.provider_failed", extra=extra)
            m.errors.append("PROVIDER_UNAVAILABLE")
            t.metrics.mode = "rules"
        finally:
            t.metrics.model_ms = int((monotonic() - started) * 1000)
    else:
        t.metrics.mode = "deterministic" if t.provider else "rules"
    m.detected_intent = planner.intent(m, t.text, proposal)
    return State(memory=m, proposal=proposal, route="constraints")


async def extract(s: State, runtime: Runtime[Turn]) -> State:
    return State(evidence=constraints.extract(runtime.context.text), route="merge")


async def merge(s: State, runtime: Runtime[Turn]) -> State:
    m = s["memory"]
    constraints.merge(m, s["evidence"])
    if m.detected_intent == "search":
        planner.search_terms(m, runtime.context.text, s.get("proposal"))
    elif m.detected_intent == "add":
        # A named request without a displayed match gets a fresh set of grounded choices.
        term = planner.named_request(runtime.context.text, s.get("proposal"))
        if term and not any(d.name.casefold() == term for d in m.candidate_dishes):
            m.active_constraints.query = term
            m.pending_quantity = planner.quantity(runtime.context.text)
            m.detected_intent = "find_to_add"
    return State(memory=m, route="clarify")


async def clarify(s: State, runtime: Runtime[Turn]) -> State:
    m = s["memory"]
    action = m.detected_intent
    if action in {
        "add",
        "update",
        "replace",
        "remove",
        "repeat",
        "find_to_add",
    } and planner.ambiguous_edit(runtime.context.text, action):
        m.pending_quantity = None
        raise Ask("Which single dish and quantity do you mean?")
    if action in {"add", "update", "replace", "find_to_add"}:
        if planner.invalid_quantity(runtime.context.text):
            raise Failure("INVALID_QUANTITY")
    if m.pending_clarification != action and action != "find_to_add":
        m.pending_quantity = None
    m.pending_clarification = None
    if action not in {"cart", "clear", "remove", "track", "cancel"}:
        clarification.check(m)
    if action == "select":
        index = planner.ordinal(runtime.context.text)
        if not index or index > len(m.candidate_dishes):
            raise Ask("Which listed option do you mean?")
        choice = m.candidate_dishes[index - 1]
        m.selected_dish = choice.dish_id
        m.selected_restaurant = choice.restaurant_id
        return State(
            memory=m,
            kind="selection",
            message=streaming.options([choice]),
            data=choice.model_dump(),
            route="respond",
        )
    if action == "clarify":
        raise Ask("What would you like to find or change?")
    if action in {"track", "cancel"} and not (
        m.current_order_id or planner.order_id(runtime.context.text)
    ):
        raise Ask("Which order ID do you mean?", action)
    return State(memory=m, route="plan")


async def plan(s: State, runtime: Runtime[Turn]) -> State:
    # No route from the semantic planner to the checkout gate.
    action = s["memory"].detected_intent
    route = {
        "usual": "personal",
        "history": "personal",
        "preferences": "personal",
        "search": "discover",
        "find_to_add": "discover",
        "track": "orders",
        "cancel": "orders",
        "preview": "preview",
    }.get(action, "cart")
    return State(route=route)


async def personal(s: State, runtime: Runtime[Turn]) -> State:
    t = runtime.context
    m = s["memory"]
    answer = await personalization.respond(m, t.text, t.tools, t.response_id)
    if answer is None:
        return State(memory=m, route="discover")
    kind, message = answer
    return State(memory=m, route="respond", kind=kind, message=message)


async def discover(s: State, runtime: Runtime[Turn]) -> State:
    m = s["memory"]
    m.candidate_dishes = []
    candidates = await actions.discover(m, runtime.context.tools)
    return State(memory=m, candidates=candidates, route="validate")


async def validate(s: State, runtime: Runtime[Turn]) -> State:
    # Schema validation happens for each tool at the wire boundary. Also verify
    # the candidate set is consistent with the request before presenting it.
    m = s["memory"]
    items = s["candidates"]
    if len({d.dish_id for d in items}) != len(items):
        raise Failure("INVALID_TOOL_RESULT")
    for item in items:
        if (
            set(item.allergens).intersection(m.temporary_allergen_restrictions)
            or (
                m.temporary_diet_restrictions is not None
                and not diet.accepts(
                    m.temporary_diet_restrictions, item.veg_type, item.jain_friendly
                )
            )
            or (m.budget is not None and item.price_paise > 100 * m.budget)
            or (
                m.maximum_eta is not None
                and (item.eta_minutes is None or item.eta_minutes > m.maximum_eta)
            )
        ):
            raise Failure("INVALID_TOOL_RESULT")
    return State(route="rank")


async def rank(s: State, runtime: Runtime[Turn]) -> State:
    m = s["memory"]
    t = runtime.context
    prefs = (
        await t.tools.preferences(personalization.meal(t.text))
        if personalization.recommend(t.text)
        else None
    )
    choices = actions.rank(m, s["candidates"], prefs)
    m.candidate_dishes = choices
    if not choices:
        raise Ask("Nothing matched those filters. Which food or cuisine should I try instead?")
    if len({d.restaurant_id for d in choices}) == 1:
        m.selected_restaurant = choices[0].restaurant_id
    if m.detected_intent == "find_to_add":
        m.pending_clarification = "add"
        return State(
            memory=m,
            kind="clarification",
            message=streaming.options(choices) + "\nWhich option should I add?",
            data={"dishes": [d.model_dump() for d in choices]},
            route="respond",
        )
    if s.get("broadened"):
        return State(
            memory=m,
            kind="options",
            message="Here are eligible alternatives within your limits:\n"
            + streaming.options(choices),
            data={"dishes": [d.model_dump() for d in choices], "alternatives": True},
            route="respond",
        )
    return State(
        memory=m,
        kind="options",
        message=streaming.options(choices),
        data={"dishes": [d.model_dump() for d in choices]},
        route="respond",
    )


async def cart(s: State, runtime: Runtime[Turn]) -> State:
    m = s["memory"]
    t = runtime.context
    swap = planner.MILDER_SWAP.fullmatch(t.text) if m.detected_intent == "replace" else None
    if swap or m.detected_intent == "milder_source":
        choices = await actions.milder_options(m, swap[1] if swap else t.text, t.tools)
        return State(
            memory=m,
            kind="clarification",
            message=streaming.options(choices) + "\nWhich milder option should I use instead?",
            data={"dishes": [d.model_dump() for d in choices], "replacement_for": m.selected_dish},
            route="respond",
        )
    view = await actions.edit(m, t.text, t.tools)
    m.cart_snapshot = view
    return State(
        memory=m,
        kind="cart",
        message="\n".join(streaming.lines(view)) if view.items else "Your cart is empty.",
        data=view.model_dump(mode="json"),
        route="respond",
    )


async def preview(s: State, runtime: Runtime[Turn]) -> State:
    m = s["memory"]
    t = runtime.context
    cart = await actions.checked_cart(m, t.tools)
    review = await t.tools.preview(cart.version, f"preview:{t.response_id}")
    if (
        review.cart_version != cart.version
        or review.total_paise != cart.total_paise
        or review.items != cart.items
        or review.requires_additional_confirmation != (review.total_paise > 200_000)
    ):
        raise Failure("CONFIRMATION_STALE")
    t.vault.remember(
        m,
        Approval(
            owner=m.authenticated_user,
            conversation=m.conversation_id,
            prompt=t.response_id,
            expires=review.expires_at,
            confirmation_id=review.confirmation_id,
            version=review.cart_version,
            total=review.total_paise,
        ),
    )
    return State(
        memory=m,
        kind="preview",
        message="\n".join(streaming.lines(review)) + "\nDo you approve this order?",
        data=streaming.public_preview(review),
        route="wait",
    )


async def wait_for_user(s: State, runtime: Runtime[Turn]) -> State:
    # Yield control to the HTTP host, which atomically saves this prompt before replying.
    return State(route="respond")


async def checkout(s: State, runtime: Runtime[Turn]) -> State:
    m = s["memory"]
    t = runtime.context
    approval = t.vault.consume(m)
    result = await t.tools.decision(approval, t.incoming)
    if isinstance(result, Challenge):
        if (
            approval.challenge_id
            or result.total_paise != approval.total
            or approval.total <= 200_000
        ):
            raise Failure("INVALID_CHALLENGE")
        next_stage = approval.model_copy(
            update={
                "prompt": t.response_id,
                "challenge_id": result.challenge_id,
                "expires": result.expires_at,
            }
        )
        t.vault.remember(m, next_stage)
        return State(
            memory=m,
            kind="second_approval",
            message=f"Your total is {streaming.money(result.total_paise)}. "
            "Do you separately approve this high-value order?",
            data=result.model_dump(mode="json", exclude={"challenge_id"}),
            route="wait",
        )
    if isinstance(result, Declined):
        return State(
            memory=m,
            kind="declined",
            message="Order declined. Your cart is unchanged.",
            route="respond",
        )
    assert isinstance(result, Receipt)
    m.current_order_id = result.order_id
    m.cart_snapshot = None
    m.budget = None
    m.temporary_diet_restrictions = None
    m.temporary_allergen_restrictions = []
    return State(
        memory=m,
        kind="placed",
        message=f"Order {result.order_id} placed for " + streaming.money(result.total_paise) + ".",
        data=result.model_dump(mode="json"),
        route="respond",
    )


async def orders(s: State, runtime: Runtime[Turn]) -> State:
    m = s["memory"]
    t = runtime.context
    oid = planner.order_id(t.text) or m.current_order_id
    if oid is None:
        raise Ask("Which order ID do you mean?")
    result = await t.tools.order(str(oid), cancel=m.detected_intent == "cancel")
    if result.order_id != oid:
        raise Failure("INVALID_TOOL_RESULT")
    m.current_order_id = oid
    eta = result.estimated_delivery_time
    status = f"Order {oid} is {result.status.value.replace('_', ' ').lower()}."
    if eta and result.status not in {"CANCELLED", "DELIVERED"}:
        status += " Estimated delivery " + eta.isoformat() + "."
    return State(
        memory=m,
        kind="tracking",
        message=status,
        data=result.model_dump(mode="json"),
        route="respond",
    )


QUESTIONS = {
    "RESTAURANT_CONFLICT": "Your cart is from another restaurant. Which restaurant should I keep?",
    "LOCATION_REQUIRED": "Which delivery address can you set as your default with coordinates?",
    "BUDGET_EXCEEDED": "That would exceed your limit. Would you like cheaper options?",
    "ETA_EXCEEDED": "The cart exceeds your delivery time. Which item should I change?",
    "CONSTRAINT_CONFLICT": "Your cart conflicts with these limits. Which item should I change?",
    "DIET_VIOLATION": "That conflicts with your diet. Which other dish should I try?",
    "ALLERGEN_CONFLICT": "That conflicts with your exclusions. Which other dish should I try?",
    "APPROVAL_MISMATCH": "That reply has no matching review. Would you like a fresh preview?",
    "CONFIRMATION_EXPIRED": "The review expired. Would you like a fresh preview?",
    "EMPTY_CART": "Your cart is empty. What would you like to eat?",
}
NOTICES = {
    "SENSITIVE_INPUT": "Please keep credentials out of chat.",
    "OUTCOME_UNKNOWN": "Placement could not be verified. Check Your orders before ordering again.",
    "TOOL_LIMIT": "This turn reached its tool limit. Check the cart before continuing.",
    "TOOL_UNAVAILABLE": "Commerce could not be reached. Check your cart or orders before retrying.",
    "CART_VERSION_CONFLICT": "The cart changed. View it again before continuing.",
    "NOT_FOUND": "I could not find that item or order.",
}


async def recover(s: State, runtime: Runtime[Turn]) -> State:
    m = s["memory"]
    code = m.errors[-1]
    runtime.context.vault.reset(m)
    if code == "OUTCOME_UNKNOWN":
        m.high_value_approval_state = "uncertain"
    if code in QUESTIONS:
        m.pending_clarification = {
            "APPROVAL_MISMATCH": "fresh",
            "CONFIRMATION_EXPIRED": "fresh",
            "BUDGET_EXCEEDED": "cheaper",
        }.get(code, "clarify")
        return State(memory=m, kind="clarification", message=QUESTIONS[code], route="respond")
    return State(
        memory=m,
        kind="error",
        message=NOTICES.get(
            code, "I couldn't complete that request. " + code.replace("_", " ").capitalize() + "."
        ),
        route="respond",
    )


async def respond(state: State, *, runtime: Runtime[Turn]) -> State:
    s = state
    m = s["memory"]
    m.tool_call_count = len(runtime.context.tools.calls)
    message = localized.render(m.language, s["kind"], s["message"], s.get("data", {}))
    m.messages = [*m.messages[-8:], runtime.context.incoming.text, message]
    return State(memory=m, message=message)


def next_node(s: State) -> str:
    return s["route"]


builder = StateGraph(State, context_schema=Turn)
nodes: dict[str, Node] = {
    "understand": understand,
    "constraints": extract,
    "merge": merge,
    "validate": validate,
    "clarify": clarify,
    "plan": plan,
    "personal": personal,
    "discover": discover,
    "rank": rank,
    "cart": cart,
    "preview": preview,
    "wait": wait_for_user,
    "checkout": checkout,
    "orders": orders,
    "recover": recover,
}
for name, node in nodes.items():
    builder.add_node(name, guarded(node))
    builder.add_conditional_edges(name, next_node)
builder.add_node("respond", respond)
builder.add_edge(START, "understand")
builder.add_edge("respond", END)
graph = builder.compile()


async def run_turn(memory: Memory, turn: Turn) -> Reply:
    start = monotonic()
    with tracing_context(enabled=False):
        final = await graph.ainvoke(
            State(memory=memory), context=turn, config={"recursion_limit": 14}
        )
    turn.metrics.elapsed_ms = int((monotonic() - start) * 1000)
    turn.metrics.tool_calls = memory.tool_call_count
    return Reply(
        conversation_id=memory.conversation_id,
        message_id=turn.response_id,
        message=final["message"],
        language=memory.language,
        intent=memory.detected_intent,
        kind=final["kind"],
        data=final.get("data", {}),
        errors=memory.errors,
        metrics=turn.metrics,
    )
