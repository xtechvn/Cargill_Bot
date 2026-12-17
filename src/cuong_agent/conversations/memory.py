"""In-memory ConversationRepository for unit tests (no Mongo)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from cuong_agent.conversations.models import (
    DEFAULT_TITLE,
    ChatMessage,
    ChatModeKind,
    Conversation,
    MessageRole,
    OwnerKind,
)
from cuong_agent.conversations.plain_text import strip_markdown_plain
from cuong_agent.conversations.titles import title_from_first_message

RETENTION_DAYS = 30


def _utcnow() -> datetime:
    return datetime.now(UTC)


class MemoryConversationRepository:
    def __init__(self, *, retention_days: int = RETENTION_DAYS) -> None:
        self._retention = retention_days
        self._convos: dict[str, Conversation] = {}
        self._msgs: dict[str, list[ChatMessage]] = {}
        self._lock = asyncio.Lock()

    def _expires(self, now: datetime) -> datetime:
        return now + timedelta(days=self._retention)

    async def ensure_indexes(self) -> None:
        return None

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
    ) -> Conversation:
        async with self._lock:
            ts = now or _utcnow()
            conv = Conversation(
                id=conversation_id,
                owner_id=owner_id,
                owner_kind=owner_kind,
                mode=mode,
                title=title or "Hội thoại mới",
                created_at=ts,
                updated_at=ts,
                expires_at=self._expires(ts),
                owner_roles=list(owner_roles or []),
            )
            self._convos[conversation_id] = conv
            self._msgs.setdefault(conversation_id, [])
            return conv

    async def get_conversation(
        self, conversation_id: str, *, owner_id: str
    ) -> Conversation | None:
        conv = self._convos.get(conversation_id)
        if conv is None or conv.deleted_at is not None:
            return None
        if conv.owner_id != owner_id:
            return None
        return conv

    async def list_conversations(
        self,
        *,
        owner_id: str,
        mode: ChatModeKind,
        q: str | None = None,
        cursor: str | None = None,
        limit: int = 30,
    ) -> tuple[list[Conversation], str | None]:
        items = [
            c
            for c in self._convos.values()
            if c.owner_id == owner_id and c.mode == mode and c.deleted_at is None
        ]
        if q:
            ql = q.lower()
            items = [c for c in items if ql in c.title.lower()]
        items.sort(key=lambda c: c.updated_at, reverse=True)
        start = 0
        if cursor:
            for i, c in enumerate(items):
                if c.id == cursor:
                    start = i + 1
                    break
        page = items[start : start + limit]
        next_c = page[-1].id if len(items) > start + limit else None
        return page, next_c

    async def rename_conversation(
        self, conversation_id: str, *, owner_id: str, title: str
    ) -> Conversation | None:
        conv = await self.get_conversation(conversation_id, owner_id=owner_id)
        if conv is None:
            return None
        updated = conv.model_copy(
            update={"title": title.strip()[:200], "updated_at": _utcnow(), "expires_at": self._expires(_utcnow())}
        )
        self._convos[conversation_id] = updated
        return updated

    async def soft_delete_conversation(
        self, conversation_id: str, *, owner_id: str
    ) -> bool:
        conv = await self.get_conversation(conversation_id, owner_id=owner_id)
        if conv is None:
            return False
        self._convos[conversation_id] = conv.model_copy(update={"deleted_at": _utcnow()})
        return True

    async def append_message(
        self,
        *,
        conversation_id: str,
        owner_id: str,
        role: MessageRole,
        text: str,
        render: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> ChatMessage:
        async with self._lock:
            conv = self._convos.get(conversation_id)
            if conv is None or conv.owner_id != owner_id or conv.deleted_at is not None:
                raise KeyError("conversation_not_found")
            ts = now or _utcnow()
            msgs = self._msgs.setdefault(conversation_id, [])
            seq = (msgs[-1].seq + 1) if msgs else 1
            msg = ChatMessage(
                id=str(uuid4()),
                conversation_id=conversation_id,
                owner_id=owner_id,
                seq=seq,
                role=role,
                text=text,
                render=dict(render or {}),
                created_at=ts,
                expires_at=self._expires(ts),
            )
            msgs.append(msg)
            preview = strip_markdown_plain(text, max_chars=120)
            updates: dict[str, Any] = {
                "updated_at": ts,
                "expires_at": self._expires(ts),
                "message_count": len(msgs),
                "last_message_preview": preview,
            }
            # First user message → set title if still default (never renamed)
            prior_user = any(m.role == "user" for m in msgs[:-1])
            if (
                role == "user"
                and not prior_user
                and (not conv.title or conv.title.strip() == DEFAULT_TITLE)
            ):
                updates["title"] = title_from_first_message(text)
            self._convos[conversation_id] = conv.model_copy(update=updates)
            # bump message expires with conversation
            for i, m in enumerate(msgs):
                msgs[i] = m.model_copy(update={"expires_at": self._expires(ts)})
            return msg

    async def list_messages(
        self,
        *,
        conversation_id: str,
        owner_id: str,
        before_seq: int | None = None,
        limit: int = 50,
    ) -> tuple[list[ChatMessage], bool]:
        conv = await self.get_conversation(conversation_id, owner_id=owner_id)
        if conv is None:
            raise KeyError("conversation_not_found")
        msgs = list(self._msgs.get(conversation_id) or [])
        if before_seq is not None:
            msgs = [m for m in msgs if m.seq < before_seq]
        msgs.sort(key=lambda m: m.seq)
        has_more = len(msgs) > limit
        if has_more:
            msgs = msgs[-limit:]
        return msgs, has_more

    async def touch_activity(
        self, conversation_id: str, *, owner_id: str, now: datetime | None = None
    ) -> None:
        conv = await self.get_conversation(conversation_id, owner_id=owner_id)
        if conv is None:
            return
        ts = now or _utcnow()
        self._convos[conversation_id] = conv.model_copy(
            update={"updated_at": ts, "expires_at": self._expires(ts)}
        )

    async def ensure_conversation_for_chat(
        self,
        *,
        conversation_id: str,
        owner_id: str,
        owner_kind: OwnerKind,
        mode: ChatModeKind,
        owner_roles: list[str] | None = None,
        first_user_text: str | None = None,
    ) -> Conversation:
        existing = await self.get_conversation(conversation_id, owner_id=owner_id)
        if existing is not None:
            await self.touch_activity(conversation_id, owner_id=owner_id)
            return existing
        title = title_from_first_message(first_user_text or "")
        return await self.create_conversation(
            conversation_id=conversation_id,
            owner_id=owner_id,
            owner_kind=owner_kind,
            mode=mode,
            title=title,
            owner_roles=owner_roles,
        )
