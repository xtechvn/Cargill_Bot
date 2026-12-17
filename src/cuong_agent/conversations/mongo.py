"""MongoDB ConversationRepository (motor async)."""

from __future__ import annotations

import time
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
from cuong_agent.observability.logging_setup import get_logger

log = get_logger("cuong_agent.conversations.mongo")

RETENTION_DAYS = 30


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _doc_to_conv(doc: dict[str, Any]) -> Conversation:
    return Conversation(
        id=str(doc["_id"]),
        owner_id=str(doc["owner_id"]),
        owner_kind=doc["owner_kind"],
        mode=doc["mode"],
        title=str(doc.get("title") or "Hội thoại mới"),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
        last_message_preview=str(doc.get("last_message_preview") or ""),
        message_count=int(doc.get("message_count") or 0),
        deleted_at=doc.get("deleted_at"),
        expires_at=doc["expires_at"],
        owner_roles=list(doc.get("owner_roles") or []),
    )


def _doc_to_msg(doc: dict[str, Any]) -> ChatMessage:
    return ChatMessage(
        id=str(doc.get("_id") or ""),
        conversation_id=str(doc["conversation_id"]),
        owner_id=str(doc["owner_id"]),
        seq=int(doc["seq"]),
        role=doc["role"],
        text=str(doc.get("text") or ""),
        render=dict(doc.get("render") or {}),
        created_at=doc["created_at"],
        expires_at=doc["expires_at"],
    )


class MongoConversationRepository:
    def __init__(self, db: Any, *, retention_days: int = RETENTION_DAYS) -> None:
        self._db = db
        self._convos = db["conversations"]
        self._msgs = db["messages"]
        self._retention = retention_days

    def _expires(self, now: datetime) -> datetime:
        return now + timedelta(days=self._retention)

    async def ensure_indexes(self) -> None:
        t0 = time.perf_counter()
        await self._convos.create_index(
            [("owner_id", 1), ("deleted_at", 1), ("updated_at", -1)],
            name="owner_deleted_updated",
        )
        await self._msgs.create_index(
            [("conversation_id", 1), ("seq", 1)],
            name="conversation_seq",
            unique=True,
        )
        await self._convos.create_index(
            [("expires_at", 1)], name="ttl_conversations", expireAfterSeconds=0
        )
        await self._msgs.create_index(
            [("expires_at", 1)], name="ttl_messages", expireAfterSeconds=0
        )
        log.info(
            "mongo_indexes_ready",
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )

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
        ts = now or _utcnow()
        doc = {
            "_id": conversation_id,
            "owner_id": owner_id,
            "owner_kind": owner_kind,
            "mode": mode,
            "title": title or "Hội thoại mới",
            "created_at": ts,
            "updated_at": ts,
            "last_message_preview": "",
            "message_count": 0,
            "deleted_at": None,
            "expires_at": self._expires(ts),
            "owner_roles": list(owner_roles or []),
        }
        await self._convos.insert_one(doc)
        return _doc_to_conv(doc)

    async def get_conversation(
        self, conversation_id: str, *, owner_id: str
    ) -> Conversation | None:
        doc = await self._convos.find_one(
            {"_id": conversation_id, "owner_id": owner_id, "deleted_at": None}
        )
        return _doc_to_conv(doc) if doc else None

    async def list_conversations(
        self,
        *,
        owner_id: str,
        mode: ChatModeKind,
        q: str | None = None,
        cursor: str | None = None,
        limit: int = 30,
    ) -> tuple[list[Conversation], str | None]:
        t0 = time.perf_counter()
        filt: dict[str, Any] = {
            "owner_id": owner_id,
            "mode": mode,
            "deleted_at": None,
        }
        if q:
            filt["title"] = {"$regex": q, "$options": "i"}
        if cursor:
            cur_doc = await self._convos.find_one({"_id": cursor, "owner_id": owner_id})
            if cur_doc and cur_doc.get("updated_at") is not None:
                # Compound cursor: updated_at desc, then _id desc (ổn định khi cùng timestamp)
                filt["$or"] = [
                    {"updated_at": {"$lt": cur_doc["updated_at"]}},
                    {
                        "updated_at": cur_doc["updated_at"],
                        "_id": {"$lt": cursor},
                    },
                ]
        cursor_m = (
            self._convos.find(filt).sort([("updated_at", -1), ("_id", -1)]).limit(int(limit) + 1)
        )
        docs = await cursor_m.to_list(length=int(limit) + 1)
        next_c = None
        if len(docs) > limit:
            next_c = str(docs[limit - 1]["_id"])
            docs = docs[:limit]
        items = [_doc_to_conv(d) for d in docs]
        log.info(
            "mongo_list_conversations",
            conversation_count=len(items),
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )
        return items, next_c

    async def rename_conversation(
        self, conversation_id: str, *, owner_id: str, title: str
    ) -> Conversation | None:
        from pymongo import ReturnDocument

        ts = _utcnow()
        res = await self._convos.find_one_and_update(
            {"_id": conversation_id, "owner_id": owner_id, "deleted_at": None},
            {
                "$set": {
                    "title": title.strip()[:200],
                    "updated_at": ts,
                    "expires_at": self._expires(ts),
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        return _doc_to_conv(res) if res else None

    async def soft_delete_conversation(
        self, conversation_id: str, *, owner_id: str
    ) -> bool:
        res = await self._convos.update_one(
            {"_id": conversation_id, "owner_id": owner_id, "deleted_at": None},
            {"$set": {"deleted_at": _utcnow()}},
        )
        return bool(res.modified_count)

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
        conv = await self.get_conversation(conversation_id, owner_id=owner_id)
        if conv is None:
            raise KeyError("conversation_not_found")
        ts = now or _utcnow()
        last = await self._msgs.find_one(
            {"conversation_id": conversation_id},
            sort=[("seq", -1)],
        )
        seq = int(last["seq"]) + 1 if last else 1
        expires = self._expires(ts)
        doc = {
            "_id": str(uuid4()),
            "conversation_id": conversation_id,
            "owner_id": owner_id,
            "seq": seq,
            "role": role,
            "text": text,
            "render": dict(render or {}),
            "created_at": ts,
            "expires_at": expires,
        }
        await self._msgs.insert_one(doc)
        preview = strip_markdown_plain(text, max_chars=120)
        set_fields: dict[str, Any] = {
            "updated_at": ts,
            "expires_at": expires,
            "last_message_preview": preview,
        }
        if (
            role == "user"
            and seq == 1
            and (not conv.title or conv.title.strip() == DEFAULT_TITLE)
        ):
            # First message overall is user — set title if still default
            set_fields["title"] = title_from_first_message(text)
        elif role == "user" and (not conv.title or conv.title.strip() == DEFAULT_TITLE):
            prior = await self._msgs.find_one(
                {
                    "conversation_id": conversation_id,
                    "owner_id": owner_id,
                    "role": "user",
                    "seq": {"$lt": seq},
                }
            )
            if prior is None:
                set_fields["title"] = title_from_first_message(text)
        await self._convos.update_one(
            {"_id": conversation_id, "owner_id": owner_id},
            {"$set": set_fields, "$inc": {"message_count": 1}},
        )
        await self._msgs.update_many(
            {"conversation_id": conversation_id},
            {"$set": {"expires_at": expires}},
        )
        return _doc_to_msg(doc)

    async def list_messages(
        self,
        *,
        conversation_id: str,
        owner_id: str,
        before_seq: int | None = None,
        limit: int = 50,
    ) -> tuple[list[ChatMessage], bool]:
        t0 = time.perf_counter()
        conv = await self.get_conversation(conversation_id, owner_id=owner_id)
        if conv is None:
            raise KeyError("conversation_not_found")
        filt: dict[str, Any] = {"conversation_id": conversation_id, "owner_id": owner_id}
        if before_seq is not None:
            filt["seq"] = {"$lt": int(before_seq)}
        docs = (
            await self._msgs.find(filt)
            .sort("seq", -1)
            .limit(int(limit) + 1)
            .to_list(length=int(limit) + 1)
        )
        has_more = len(docs) > limit
        if has_more:
            docs = docs[:limit]
        docs.reverse()  # ascending seq for UI
        msgs = [_doc_to_msg(d) for d in docs]
        log.info(
            "mongo_list_messages",
            conversation_id=conversation_id,
            message_count=len(msgs),
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )
        return msgs, has_more

    async def touch_activity(
        self, conversation_id: str, *, owner_id: str, now: datetime | None = None
    ) -> None:
        ts = now or _utcnow()
        expires = self._expires(ts)
        await self._convos.update_one(
            {"_id": conversation_id, "owner_id": owner_id, "deleted_at": None},
            {"$set": {"updated_at": ts, "expires_at": expires}},
        )
        await self._msgs.update_many(
            {"conversation_id": conversation_id, "owner_id": owner_id},
            {"$set": {"expires_at": expires}},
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
        try:
            return await self.create_conversation(
                conversation_id=conversation_id,
                owner_id=owner_id,
                owner_kind=owner_kind,
                mode=mode,
                title=title,
                owner_roles=owner_roles,
            )
        except Exception:
            # race: another request created it
            again = await self.get_conversation(conversation_id, owner_id=owner_id)
            if again is None:
                raise
            return again
