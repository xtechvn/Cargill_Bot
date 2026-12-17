"""Typed conversation / message models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_serializer

from cuong_agent.conversations.timefmt import iso_z

OwnerKind = Literal["cms", "anon"]
ChatModeKind = Literal["staff", "driver"]
MessageRole = Literal["user", "assistant", "system", "tool"]

DEFAULT_TITLE = "Hội thoại mới"


class Conversation(BaseModel):
    id: str = Field(description="LangGraph thread_id (uuid)")
    owner_id: str
    owner_kind: OwnerKind
    mode: ChatModeKind
    title: str
    created_at: datetime
    updated_at: datetime
    last_message_preview: str = ""
    message_count: int = 0
    deleted_at: datetime | None = None
    expires_at: datetime
    owner_roles: list[str] = Field(default_factory=list)

    @field_serializer("created_at", "updated_at", "expires_at", "deleted_at", when_used="json")
    def _ser_dt(self, v: datetime | None) -> str | None:
        return None if v is None else iso_z(v)


class ChatMessage(BaseModel):
    id: str | None = None
    conversation_id: str
    owner_id: str
    seq: int
    role: MessageRole
    text: str = ""
    render: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    expires_at: datetime

    @field_serializer("created_at", "expires_at", when_used="json")
    def _ser_dt(self, v: datetime) -> str:
        return iso_z(v)


class ConversationCreate(BaseModel):
    mode: ChatModeKind | None = None
    title: str | None = None


class ConversationPatch(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ConversationListItem(BaseModel):
    id: str
    title: str
    updated_at: datetime
    created_at: datetime
    last_message_preview: str
    message_count: int
    mode: ChatModeKind
    group: Literal["today", "yesterday", "week", "older"]

    @field_serializer("created_at", "updated_at", when_used="json")
    def _ser_dt(self, v: datetime) -> str:
        return iso_z(v)


class ConversationListResponse(BaseModel):
    items: list[ConversationListItem]
    next_cursor: str | None = None


class MessageListResponse(BaseModel):
    conversation_id: str
    messages: list[ChatMessage]
    has_more: bool = False
