"""Conversation topic APIs."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response

from cuong_agent.api.auth_routes import resolve_request_user
from cuong_agent.auth.session import (
    ANON_COOKIE,
    ANON_MAX_AGE_S,
    SessionUser,
    sign_anon_id,
)
from cuong_agent.config import Settings
from cuong_agent.conversations.grouping import to_list_item
from cuong_agent.conversations.models import (
    ConversationCreate,
    ConversationListResponse,
    ConversationPatch,
    MessageListResponse,
)
from cuong_agent.conversations.repository import ConversationRepository
from cuong_agent.observability.logging_setup import get_logger

log = get_logger("cuong_agent.conversations.api")


def create_conversation_router(
    settings: Settings,
    *,
    get_repo: Any,
) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["conversations"])

    async def require_user(request: Request, response: Response) -> SessionUser:
        user = resolve_request_user(request, settings)
        if settings.chat_mode == "staff":
            if user is not None:
                return user
            if settings.resolve_sso_secret():
                raise HTTPException(401, "Vui lòng đăng nhập CMS")
            return SessionUser(
                owner_id="local-staff", owner_kind="cms", name="Local", roles=()
            )
        if user is None:
            anon, signed = sign_anon_id(settings.resolve_session_secret())
            response.set_cookie(
                ANON_COOKIE,
                signed,
                httponly=True,
                samesite="lax",
                max_age=ANON_MAX_AGE_S,
                path="/",
            )
            return SessionUser(owner_id=anon, owner_kind="anon", name="Khách", roles=())
        return user

    def repo() -> ConversationRepository:
        r = get_repo()
        if r is None:
            raise HTTPException(503, "Conversation store chưa sẵn sàng")
        return r  # type: ignore[no-any-return]

    @router.get("/conversations", response_model=ConversationListResponse)
    async def list_conversations(
        request: Request,
        response: Response,
        mode: str | None = None,
        q: str | None = None,
        cursor: str | None = None,
        limit: int = Query(default=30, ge=1, le=100),
    ) -> ConversationListResponse:
        user = await require_user(request, response)
        chat_mode = (mode or settings.chat_mode).strip()  # type: ignore[assignment]
        if chat_mode not in {"staff", "driver"}:
            raise HTTPException(400, "mode không hợp lệ")
        # Staff/driver topics listed separately per mode
        if settings.chat_mode == "staff" and chat_mode != "staff":
            chat_mode = "staff"
        if settings.chat_mode == "driver" and chat_mode != "driver":
            chat_mode = "driver"
        # Fetch a bit more so we can hide empty (0-message) drafts
        fetch_limit = min(100, int(limit) + 10)
        items, next_c = await repo().list_conversations(
            owner_id=user.owner_id,
            mode=chat_mode,  # type: ignore[arg-type]
            q=q,
            cursor=cursor,
            limit=fetch_limit,
        )
        visible = [c for c in items if c.message_count > 0][:limit]
        # Cursor from last *fetched* page item so pagination still advances
        return ConversationListResponse(
            items=[
                to_list_item(c, tz_name=settings.business_timezone) for c in visible
            ],
            next_cursor=next_c,
        )

    @router.post("/conversations")
    async def create_conversation(
        request: Request,
        response: Response,
        body: ConversationCreate | None = None,
    ) -> dict[str, Any]:
        from uuid import uuid4

        user = await require_user(request, response)
        body = body or ConversationCreate()
        mode = body.mode or settings.chat_mode  # type: ignore[assignment]
        if settings.chat_mode == "staff":
            mode = "staff"
        if settings.chat_mode == "driver":
            mode = "driver"
        cid = str(uuid4())
        title = (body.title or "").strip() or "Hội thoại mới"
        conv = await repo().create_conversation(
            conversation_id=cid,
            owner_id=user.owner_id,
            owner_kind=user.owner_kind,
            mode=mode,  # type: ignore[arg-type]
            title=title,
            owner_roles=list(user.roles),
        )
        return {"id": conv.id, "title": conv.title, "mode": conv.mode}

    @router.get("/conversations/{conversation_id}/messages", response_model=MessageListResponse)
    async def list_messages(
        conversation_id: str,
        request: Request,
        response: Response,
        before_seq: int | None = None,
        limit: int = Query(default=50, ge=1, le=200),
    ) -> MessageListResponse:
        user = await require_user(request, response)
        try:
            msgs, has_more = await repo().list_messages(
                conversation_id=conversation_id,
                owner_id=user.owner_id,
                before_seq=before_seq,
                limit=limit,
            )
        except KeyError:
            raise HTTPException(404, "Không tìm thấy hội thoại") from None
        # Ownership miss also 404
        owned = await repo().get_conversation(conversation_id, owner_id=user.owner_id)
        if owned is None:
            raise HTTPException(404, "Không tìm thấy hội thoại")
        return MessageListResponse(
            conversation_id=conversation_id, messages=msgs, has_more=has_more
        )

    @router.patch("/conversations/{conversation_id}")
    async def patch_conversation(
        conversation_id: str,
        body: ConversationPatch,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        user = await require_user(request, response)
        updated = await repo().rename_conversation(
            conversation_id, owner_id=user.owner_id, title=body.title
        )
        if updated is None:
            raise HTTPException(404, "Không tìm thấy hội thoại")
        return {"id": updated.id, "title": updated.title}

    @router.delete("/conversations/{conversation_id}")
    async def delete_conversation(
        conversation_id: str,
        request: Request,
        response: Response,
    ) -> dict[str, str]:
        user = await require_user(request, response)
        ok = await repo().soft_delete_conversation(
            conversation_id, owner_id=user.owner_id
        )
        if not ok:
            raise HTTPException(404, "Không tìm thấy hội thoại")
        return {"status": "ok"}

    return router
