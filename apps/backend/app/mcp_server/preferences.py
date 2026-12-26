from app.guardrails.errors import Code, Denied
from app.schemas.cart import CartView
from app.schemas.preferences import (
    AcceptUsual,
    History,
    HistoryQuery,
    Preferences,
    PreferencesQuery,
    Suggestion,
    UsualQuery,
)
from app.services.cart import CartService
from app.services.preferences import history, preferences
from app.services.usual import propose_usual


async def get_order_history(service: CartService, data: HistoryQuery) -> History:
    return await history(service.db, service.owner.user_id, data)


async def get_preferences(service: CartService, data: PreferencesQuery) -> Preferences:
    return await preferences(service.db, service.owner.user_id, data.meal)


async def get_usual_order(service: CartService, data: UsualQuery) -> Suggestion:
    try:
        proposal = await propose_usual(service, data)
        return proposal.suggestion if proposal else Suggestion(status="empty")
    except Denied as blocked:
        return Suggestion(status="blocked", reason=blocked.code)
    finally:
        # A read may simulate tighter cart constraints. It must never publish them.
        await service.db.rollback()


async def add_usual_to_cart(service: CartService, data: AcceptUsual) -> CartView:
    proposal = await propose_usual(service, data)
    if not proposal or proposal.suggestion.offer_id != data.offer_id:
        raise Denied(Code.CART_VERSION_CONFLICT)
    await service.save(proposal.basket, proposal.lines, proposal.quote)
    return proposal.quote.view
