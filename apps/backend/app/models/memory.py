"""Owner-scoped soft preference memories and sanitized thread summaries."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Entity


class UserMemory(Entity):
    __tablename__ = "user_memories"
    __table_args__ = (
        CheckConstraint(
            "category IN ('like','dislike','cuisine','spice','restaurant',"
            "'dish','meal_habit','note')",
            name="category",
        ),
        CheckConstraint("polarity IN ('positive','negative','neutral')", name="polarity"),
        CheckConstraint("meal IN ('breakfast','lunch','dinner','late')", name="meal"),
        CheckConstraint("source IN ('explicit','inferred')", name="source"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence"),
        CheckConstraint("evidence_count > 0", name="evidence_count"),
        CheckConstraint("btrim(canonical_key) <> ''", name="canonical_key"),
        CheckConstraint("btrim(display_text) <> ''", name="display_text"),
        CheckConstraint(
            "vector_status IN ('none','pending','synced','failed')",
            name="vector_status",
        ),
        Index(
            "uq_user_memories_key",
            "user_id",
            "category",
            "canonical_key",
            text("coalesce(meal, '')"),
            unique=True,
        ),
        Index("ix_user_memories_user_source_seen", "user_id", "source", "last_seen_at"),
        Index(
            "ix_user_memories_vector_sync",
            "user_id",
            "vector_status",
            postgresql_where=text("vector_status IN ('pending','failed')"),
        ),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(24))
    polarity: Mapped[str] = mapped_column(String(16))
    canonical_key: Mapped[str] = mapped_column(String(80))
    display_text: Mapped[str] = mapped_column(String(240))
    meal: Mapped[str | None] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16))
    pinned: Mapped[bool] = mapped_column(Boolean, server_default="false")
    confidence: Mapped[float] = mapped_column(Float, server_default="1.0")
    evidence_count: Mapped[int] = mapped_column(Integer, server_default="1")
    source_conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    vector_status: Mapped[str] = mapped_column(String(16), server_default="none")
    embedding_model: Mapped[str | None] = mapped_column(String(100))


class ConversationSummary(Base):
    __tablename__ = "conversation_summaries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "conversation_id"],
            ["conversations.user_id", "conversations.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("btrim(title) <> ''", name="title"),
        CheckConstraint("btrim(summary_text) <> ''", name="summary_text"),
        CheckConstraint(
            "last_restaurant_id IS NULL OR last_restaurant_id ~ '^R[0-9]{3}$'",
            name="restaurant_id",
        ),
        CheckConstraint(
            "vector_status IN ('none','pending','synced','failed')",
            name="vector_status",
        ),
        Index("ix_conversation_summaries_user_updated", "user_id", "updated_at"),
    )
    conversation_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(80))
    summary_text: Mapped[str] = mapped_column(String(600))
    last_intent: Mapped[str] = mapped_column(String(32))
    last_cuisine: Mapped[str | None] = mapped_column(String(80))
    last_restaurant_id: Mapped[str | None] = mapped_column(String(4))
    last_restaurant_name: Mapped[str | None] = mapped_column(String(120))
    last_dish_ids: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    order_placed_id: Mapped[UUID | None]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    vector_status: Mapped[str] = mapped_column(String(16), server_default="none")
    embedding_model: Mapped[str | None] = mapped_column(String(100))

    def to_payload(self) -> dict[str, Any]:
        return {
            "conversation_id": str(self.conversation_id),
            "title": self.title,
            "summary_text": self.summary_text,
            "last_intent": self.last_intent,
            "last_cuisine": self.last_cuisine,
            "last_restaurant_id": self.last_restaurant_id,
            "last_restaurant_name": self.last_restaurant_name,
            "last_dish_ids": list(self.last_dish_ids),
            "order_placed_id": str(self.order_placed_id) if self.order_placed_id else None,
            "updated_at": self.updated_at.isoformat(),
        }
