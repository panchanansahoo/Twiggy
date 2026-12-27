"""Authenticated MCP adapters for soft preference memory and confirmed Profile saves."""

from sqlalchemy import select

from app.core.preferences import allergen as normalize_allergen
from app.guardrails.diet import strictest
from app.guardrails.errors import Code, Denied
from app.models.catalog import Allergen, Diet
from app.models.identity import UserAllergen, UserProfile
from app.schemas.identity import ProfilePatch
from app.schemas.memory import (
    ApplyProfileResult,
    ClearMemoriesInput,
    ForgetInput,
    ForgetResult,
    MemoryListResult,
    MemoryQuery,
    MemoryView,
    ProfileUpdateProposal,
    RememberInput,
    SummaryListQuery,
    SummaryListResult,
)
from app.services import memories, profiles
from app.services.cart import CartService

_DIET_RANK = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}


async def recall_memories(service: CartService, data: MemoryQuery) -> MemoryListResult:
    return await memories.list_memories(
        service.db,
        service.owner.user_id,
        data,
        embedder=service.embedder,
        store=service.vector_store,
        include_summaries=True,
    )


async def remember_memory(service: CartService, data: RememberInput) -> MemoryView:
    view, pruned = await memories.upsert_memory(
        service.db,
        service.owner.user_id,
        data,
        embedder=service.embedder,
        store=service.vector_store,
    )
    await service.db.commit()
    await memories.sync_memory_vector(
        service.db,
        service.owner.user_id,
        view,
        embedder=service.embedder,
        store=service.vector_store,
        pruned_ids=pruned,
    )
    return view


async def forget_memory(service: CartService, data: ForgetInput) -> ForgetResult:
    return await memories.forget_memory(
        service.db,
        service.owner.user_id,
        data,
        store=service.vector_store,
    )


async def clear_all_memories(service: CartService, data: ClearMemoriesInput) -> ForgetResult:
    if not data.confirm:
        raise Denied(Code.VALIDATION_ERROR)
    count = await memories.clear_all_memories(
        service.db,
        service.owner.user_id,
        store=service.vector_store,
    )
    return ForgetResult(deleted_count=count, deleted_texts=["all memories and thread summaries"])


async def get_conversation_summaries(
    service: CartService, data: SummaryListQuery
) -> SummaryListResult:
    return await memories.list_summaries(
        service.db,
        service.owner.user_id,
        data,
        embedder=service.embedder,
        store=service.vector_store,
    )


async def inspect_profile_loosening(service: CartService, data: ProfileUpdateProposal) -> bool:
    """Authoritative check for whether a proposed Profile update weakens safety rules."""
    db = service.db
    owner = service.owner.user_id
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == owner))
    if profile is None:
        return True
    current_diet = await db.scalar(select(Diet.code).where(Diet.id == profile.diet_id))
    current_tags = set(
        (
            await db.scalars(
                select(Allergen.code).join(UserAllergen).where(UserAllergen.user_id == owner)
            )
        ).all()
    )
    if data.diet and current_diet and _DIET_RANK[data.diet] < _DIET_RANK.get(current_diet, 0):
        return True
    if data.remove_allergens:
        normalized = {normalize_allergen(t) for t in data.remove_allergens}
        if normalized & current_tags:
            return True
    if data.clear_budget and profile.budget_paise is not None:
        return True
    if data.budget is not None and profile.budget_paise is not None:
        if data.budget * 100 > profile.budget_paise:
            return True
    return False


async def apply_profile_preference(
    service: CartService, data: ProfileUpdateProposal
) -> ApplyProfileResult:
    """Trusted UI only. Apply a separately confirmed Profile safety update."""
    current = await profiles.profile(service.db, service.owner)
    patch: dict[str, object] = {}
    changed: list[str] = []
    if data.diet is not None and data.diet != current.diet:
        if not data.loosens_safety:
            strictest_diet = strictest(current.diet, data.diet)
            patch["diet"] = strictest_diet
        else:
            patch["diet"] = data.diet
        changed.append("diet")
    if data.add_allergens or data.remove_allergens:
        tags = set(current.allergens)
        for t in data.add_allergens:
            tags.add(normalize_allergen(t))
        if data.loosens_safety:
            for t in data.remove_allergens:
                tags.discard(normalize_allergen(t))
        next_tags = sorted(tags)
        if next_tags != sorted(current.allergens):
            patch["allergens"] = next_tags
            changed.append("allergens")
    if data.clear_budget and data.loosens_safety and current.budget is not None:
        patch["budget"] = None
        changed.append("budget")
    elif data.budget is not None:
        if data.loosens_safety or current.budget is None or data.budget <= current.budget:
            patch["budget"] = data.budget
            changed.append("budget")
    if data.city is not None and data.city != current.city:
        patch["city"] = data.city
        changed.append("city")
    if not patch:
        return ApplyProfileResult(
            diet=current.diet,
            allergens=list(current.allergens),
            budget=current.budget,
            city=current.city,
            changed_fields=[],
        )
    if service.owner.is_evaluation and set(patch) & {"diet", "allergens", "budget", "city"}:
        raise Denied(Code.INVALID_APPROVAL)
    if service.passwords is None:
        raise Denied(Code.VALIDATION_ERROR)
    updated = await profiles.patch_profile(
        service.db,
        service.owner,
        ProfilePatch.model_validate(patch),
        service.passwords,
    )
    return ApplyProfileResult(
        diet=updated.diet,
        allergens=list(updated.allergens),
        budget=updated.budget,
        city=updated.city,
        changed_fields=changed,
    )
