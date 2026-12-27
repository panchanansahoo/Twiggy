"""Register all mapped tables for migrations and application metadata."""

from app.db.base import Base
from app.models import catalog, commerce, conversation, group, identity, memory

__all__ = ["Base", "catalog", "commerce", "conversation", "group", "identity", "memory"]
