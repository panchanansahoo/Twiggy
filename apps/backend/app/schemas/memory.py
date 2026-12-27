"""Strict contracts for owner-scoped soft memories and sanitized thread summaries."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.identity import Input
from app.schemas.preferences import Meal

MemoryCategory = Literal[
    "like", "dislike", "cuisine", "spice", "restaurant", "dish", "meal_habit", "note"
]
MemoryPolarity = Literal["positive", "negative", "neutral"]
MemorySource = Literal["explicit", "inferred"]
VectorStatus = Literal["none", "pending", "synced", "failed"]
VectorMode = Literal["pinecone", "lexical"]


class MemoryView(BaseModel):
    id: UUID
    category: MemoryCategory
    polarity: MemoryPolarity
    canonical_key: str
    display_text: str
    meal: Meal | None = None
    source: MemorySource
    pinned: bool
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_count: int = Field(ge=1)
    last_seen_at: datetime
    updated_at: datetime
    vector_status: VectorStatus = "none"
    score: float | None = None


class MemoryCreate(Input):
    category: MemoryCategory = "note"
    polarity: MemoryPolarity = "positive"
    canonical_key: str | None = Field(default=None, min_length=1, max_length=80)
    display_text: str = Field(min_length=1, max_length=240, pattern=r"\S")
    meal: Meal | None = None
    pinned: bool = True


class MemoryPatch(Input):
    display_text: str | None = Field(default=None, min_length=1, max_length=240, pattern=r"\S")
    polarity: MemoryPolarity | None = None
    meal: Meal | None = None
    pinned: bool | None = None


class MemoryQuery(Input):
    source: Literal["all", "explicit", "inferred"] = "all"
    category: MemoryCategory | None = None
    query: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=50, ge=1, le=100, strict=True)


class RememberInput(Input):
    category: MemoryCategory
    polarity: MemoryPolarity
    canonical_key: str = Field(min_length=1, max_length=80, pattern=r"\S")
    display_text: str = Field(min_length=1, max_length=240, pattern=r"\S")
    meal: Meal | None = None
    source: MemorySource = "explicit"
    pinned: bool = False
    conversation_id: UUID | None = None


class ForgetInput(Input):
    memory_id: UUID | None = None
    canonical_key: str | None = Field(default=None, min_length=1, max_length=80)
    query: str | None = Field(default=None, min_length=1, max_length=120)


class ClearMemoriesInput(Input):
    confirm: Literal[True]


class ForgetResult(BaseModel):
    deleted_count: int = Field(ge=0)
    deleted_texts: list[str] = Field(default_factory=list)
    ambiguous_matches: list[MemoryView] = Field(default_factory=list)


class ConversationSummaryView(BaseModel):
    conversation_id: UUID
    title: str
    summary_text: str
    last_intent: str
    last_cuisine: str | None = None
    last_restaurant_id: str | None = None
    last_restaurant_name: str | None = None
    last_dish_ids: list[str] = Field(default_factory=list)
    order_placed_id: UUID | None = None
    updated_at: datetime
    score: float | None = None


class SummaryListQuery(Input):
    limit: int = Field(default=10, ge=1, le=30, strict=True)
    query: str | None = Field(default=None, max_length=200)


class SummaryListResult(BaseModel):
    summaries: list[ConversationSummaryView]
    vector_mode: VectorMode = "lexical"


class MemoryListResult(BaseModel):
    memories: list[MemoryView]
    summaries: list[ConversationSummaryView] = Field(default_factory=list)
    vector_mode: VectorMode = "lexical"


class ProfileUpdateProposal(Input):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None
    add_allergens: list[str] = Field(default_factory=list, max_length=10)
    remove_allergens: list[str] = Field(default_factory=list, max_length=10)
    budget: int | None = Field(default=None, ge=0, le=92233720368547758, strict=True)
    clear_budget: bool = False
    city: str | None = Field(default=None, min_length=1, max_length=60)
    loosens_safety: bool = False


class ApplyProfileResult(BaseModel):
    diet: str
    allergens: list[str]
    budget: int | None = None
    city: str
    changed_fields: list[str] = Field(default_factory=list)
