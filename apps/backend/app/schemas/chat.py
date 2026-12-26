from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.identity import Input


class Chat(Input):
    language: Literal["auto", "en", "hi", "hinglish", "bn"] = "auto"
    input_mode: Literal["text", "voice"] = "text"
    message: str = Field(min_length=1, max_length=1500, pattern=r"\S")
    conversation_id: UUID | None = None
    reply_to: UUID | None = None


class Summary(BaseModel):
    conversation_id: UUID
    created_at: datetime
    updated_at: datetime


class Entry(BaseModel):
    message_id: UUID
    role: str
    message: str
    sequence: int
    created_at: datetime
    data: dict[str, Any]


class History(Summary):
    messages: list[Entry]
    pending_confirmation: UUID | None = None
    in_progress: bool = False
