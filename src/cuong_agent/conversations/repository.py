"""ConversationRepository interface — Mongo or in-memory."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from cuong_agent.conversations.models import (
    ChatMessage,
    ChatModeKind,
    Conversation,
    MessageRole,
    OwnerKind,
)


class ConversationRepository(Protocol):
    async def ensure_indexes(self) -> None: ...

    async def create_conversation(
        self,
        *,
        conversation_id: str,
        owner_id: str,
        owner_kind: OwnerKind,
        mode: ChatModeKind,
        title: str,
        owner_roles: list[str] | None = None,
        now: datetime | None = None,
    ) -> Conversation: ...

    async def get_conversation(
        self, conversation_id: str, *, owner_id: str
    ) -> Conversation | None: ...

    async def list_conversations(
        self,
        *,
        owner_id: str,
        mode: ChatModeKind,
        q: str | None = None,
        cursor: str | None = None,
        limit: int = 30,
    ) -> tuple[list[Conversation], str | None]: ...

    async def rename_conversation(
        self, conversation_id: str, *, owner_id: str, title: str
    ) -> Conversation | None: ...

    async def soft_delete_conversation(
        self, conversation_id: str, *, owner_id: str
    ) -> bool: ...

    async def append_message(
        self,
        *,
        conversation_id: str,
        owner_id: str,
        role: MessageRole,
        text: str,
        render: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> ChatMessage: ...

    async def list_messages(
        self,
        *,
        conversation_id: str,
        owner_id: str,
        before_seq: int | None = None,
        limit: int = 50,
    ) -> tuple[list[ChatMessage], bool]: ...

    async def touch_activity(
        self, conversation_id: str, *, owner_id: str, now: datetime | None = None
    ) -> None: ...

    async def ensure_conversation_for_chat(
        self,
        *,
        conversation_id: str,
        owner_id: str,
        owner_kind: OwnerKind,
        mode: ChatModeKind,
        owner_roles: list[str] | None = None,
        first_user_text: str | None = None,
    ) -> Conversation: ...
