"""FastAPI app: chat, SSE stream, history, static UI."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import HumanMessage

from cuong_agent.api.auth_routes import create_auth_router, resolve_request_user
from cuong_agent.api.conversation_routes import create_conversation_router
from cuong_agent.api.errors import (
    ErrorCode,
    classify_exception,
    error_body_from_exc,
    error_dict,
    new_request_id,
    sanitize_detail,
    vi_message,
)
from cuong_agent.api.schemas import (
    ChatReply,
    ChatRequest,
    ChatResponse,
    HistoryResponse,
    ModeInfo,
    PendingWriteView,
    ResumeRequest,
)
from cuong_agent.api.serialize import (
    message_to_reply,
    messages_to_replies,
    sse_token_text,
    suggested_prompts_for_mode,
)
from cuong_agent.auth.nonces import MemoryNonceStore, MongoNonceStore
from cuong_agent.auth.session import ANON_COOKIE, ANON_MAX_AGE_S, SessionUser, sign_anon_id
from cuong_agent.cms.answer_guard import EMPTY_ANSWER_VI
from cuong_agent.cms.answer_lint import answer_contains_api_jargon
from cuong_agent.cms.errors import answer_looks_like_raw_cms_error, strip_cms_error_jargon
from cuong_agent.config import Settings
from cuong_agent.conversations.memory import MemoryConversationRepository
from cuong_agent.conversations.mongo import MongoConversationRepository
from cuong_agent.frontend_version import ASSET_VERSION
from cuong_agent.graph.builder import AgentRuntime, create_runtime
from cuong_agent.observability.logging_setup import configure_logging, get_logger
from cuong_agent.observability.tracing import setup_tracing
from cuong_agent.persistence.checkpointer import open_checkpointer
from cuong_agent.persistence.mongo_client import open_mongo_db
from cuong_agent.unanswered.report import render_markdown_report
from cuong_agent.unanswered.store import UnansweredStore

log = get_logger("cuong_agent.api")


def _user_safe_assistant_text(text: str) -> str:
    """Chặn sót Lỗi CMS / HTTP / [NOT_FOUND] trước khi trả chat hoặc stream."""
    raw = (text or "").strip()
    if not raw:
        return EMPTY_ANSWER_VI
    if answer_looks_like_raw_cms_error(raw) or answer_contains_api_jargon(raw):
        cleaned = strip_cms_error_jargon(raw)
        if (
            cleaned
            and not answer_looks_like_raw_cms_error(cleaned)
            and not answer_contains_api_jargon(cleaned)
        ):
            return cleaned
        return EMPTY_ANSWER_VI
    return raw


_TOOL_STEP_VI: dict[str, str] = {
    "get_vehicle_by_plate": "Đang tra cứu biển số {plate}…",
    "get_vehicle": "Đang lấy chi tiết xe…",
    "list_vehicles": "Đang liệt kê xe…",
    "count_registrations": "Đang đếm lượt đăng ký…",
    "get_vehicle_weights": "Đang lấy trọng lượng xe…",
    "get_vehicle_audio": "Đang lấy link audio gọi cân/máng…",
    "get_trough_weights": "Đang lấy cân máng…",
    "list_vehicles_by_stage": "Đang liệt kê theo bước…",
    "get_stats_summary": "Đang lấy thống kê ngày…",
    "get_counts_by_stage": "Đang đếm xe theo bước…",
    "get_troughs_board": "Đang xem board máng…",
    "get_weighing_exceptions": "Đang xem ngoại lệ cân…",
    "get_inspections_expiring": "Đang xem đăng kiểm sắp hết hạn…",
    "get_obd_daily": "Đang lấy OBD theo ngày…",
    "get_my_vehicle": "Đang lấy thông tin xe của bạn…",
    "driver_vehicle_status": "Đang lấy trạng thái xe theo SĐT/biển…",
    "get_queue_position": "Đang xem vị trí hàng đợi…",
    "get_call_status": "Đang xem trạng thái gọi cân/máng…",
    "get_driver_inspection": "Đang xem đăng kiểm xe của bạn…",
    "get_registration_rules": "Đang lấy quy tắc đăng ký…",
    "list_lookup_types": "Đang lấy danh sách lookup…",
    "get_lookup": "Đang tra cứu mã trạng thái…",
}


def _pending_from_state(state: Any) -> list[PendingWriteView]:
    pending: list[PendingWriteView] = []
    tasks = getattr(state, "tasks", None) or []
    for task in tasks:
        interrupts = getattr(task, "interrupts", None) or []
        for item in interrupts:
            value = getattr(item, "value", item)
            if isinstance(value, dict) and value.get("type") == "approval_required":
                for pw in value.get("pending_writes", []):
                    pending.append(PendingWriteView.model_validate(pw))
    return pending


def _plate_hint(text: str) -> str | None:
    m = re.search(r"\b\d{2}\s*[A-Za-zĐđ]{1,2}\s*[-\s.]?\s*\d{3,5}\b", text)
    return m.group(0).replace(" ", "") if m else None


def _step_for_tool(name: str, user_message: str) -> str:
    template = _TOOL_STEP_VI.get(name, f"Đang gọi {name}…")
    plate = _plate_hint(user_message) or ""
    try:
        return template.format(plate=plate or "…")
    except Exception:
        return template


def _compose_user_message(body: ChatRequest) -> str:
    """Driver form: biển và/hoặc 4 số cuối (ít nhất một)."""
    msg = body.message.strip()
    plate = (body.plate or "").strip()
    last4 = (body.phone_last4 or "").strip()
    bits: list[str] = []
    if plate:
        bits.append(f"biển {plate}")
    if last4:
        bits.append(f"SĐT đuôi {last4}")
    if not bits:
        return msg
    prefix = "Xe của tôi (" + ", ".join(bits) + ")."
    return f"{prefix} {msg}".strip()


def create_app(
    runtime: AgentRuntime | None = None,
    settings: Settings | None = None,
    *,
    conversation_repo: Any | None = None,
    nonce_store: Any | None = None,
) -> FastAPI:
    cfg = settings or Settings()
    configure_logging(cfg.log_level)
    setup_tracing(cfg)

    holder: dict[str, Any] = {
        "runtime": runtime,
        "conversations": conversation_repo,
        "nonce_store": nonce_store,
    }
    owns_checkpointer = runtime is None

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        async with open_mongo_db(cfg) as db:
            if holder["conversations"] is None:
                if db is not None:
                    repo = MongoConversationRepository(
                        db, retention_days=cfg.conversation_retention_days
                    )
                    await repo.ensure_indexes()
                    holder["conversations"] = repo
                    ns = MongoNonceStore(db)
                    await ns.ensure_indexes()
                    holder["nonce_store"] = holder["nonce_store"] or ns
                else:
                    holder["conversations"] = MemoryConversationRepository(
                        retention_days=cfg.conversation_retention_days
                    )
                    holder["nonce_store"] = holder["nonce_store"] or MemoryNonceStore()
            else:
                holder["nonce_store"] = holder["nonce_store"] or MemoryNonceStore()

            if holder["runtime"] is not None:
                yield
                return
            if owns_checkpointer:
                async with open_checkpointer(cfg) as cp:
                    holder["runtime"] = await create_runtime(cfg, checkpointer=cp)
                    log.info("runtime_ready", chat_mode=cfg.chat_mode)
                    yield
                    holder["runtime"] = None
            else:
                holder["runtime"] = await create_runtime(cfg, use_memory_checkpointer=True)
                yield

    app = FastAPI(title="Cuong Agent", version="0.1.0", lifespan=lifespan)

    # Auth + conversations (nonce store may be swapped in lifespan; use getter)
    def _get_nonce() -> Any:
        return holder["nonce_store"] or MemoryNonceStore()

    # Mount auth with a proxy nonce store
    class _NonceProxy:
        async def try_consume(self, nonce: str, *, expires_at_unix: int) -> bool:
            store = _get_nonce()
            return await store.try_consume(nonce, expires_at_unix=expires_at_unix)

    app.include_router(create_auth_router(cfg, nonce_store=_NonceProxy()))
    app.include_router(
        create_conversation_router(cfg, get_repo=lambda: holder["conversations"])
    )

    def rt() -> AgentRuntime:
        if holder["runtime"] is None:
            raise HTTPException(503, "Runtime chưa sẵn sàng")
        return holder["runtime"]

    async def _require_chat_user(request: Request, response: Response) -> SessionUser:
        user = resolve_request_user(request, cfg)
        if cfg.chat_mode == "staff":
            if user is not None:
                return user
            # Production: SSO secret set → bắt buộc đăng nhập CMS
            if cfg.resolve_sso_secret():
                raise HTTPException(401, "Vui lòng đăng nhập CMS")
            # Local/tests: chưa cấu hình SSO — owner cố định không PII
            return SessionUser(
                owner_id="local-staff",
                owner_kind="cms",
                name="Local",
                roles=(),
            )
        if user is None:
            anon, signed = sign_anon_id(cfg.resolve_session_secret())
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

    async def _persist_turn(
        *,
        user: SessionUser,
        conversation_id: str,
        user_text: str,
        assistant_text: str,
    ) -> None:
        repo = holder.get("conversations")
        if repo is None:
            return
        await repo.ensure_conversation_for_chat(
            conversation_id=conversation_id,
            owner_id=user.owner_id,
            owner_kind=user.owner_kind,
            mode=cfg.chat_mode,  # type: ignore[arg-type]
            owner_roles=list(user.roles),
            first_user_text=user_text,
        )
        await repo.append_message(
            conversation_id=conversation_id,
            owner_id=user.owner_id,
            role="user",
            text=user_text,
        )
        await repo.append_message(
            conversation_id=conversation_id,
            owner_id=user.owner_id,
            role="assistant",
            text=assistant_text,
            render={"markdown": True},
        )

    def _json_error(exc: BaseException, *, request_id: str, status: int = 500) -> JSONResponse:
        body = error_body_from_exc(exc, request_id=request_id)
        log.error(
            "api_error",
            request_id=request_id,
            code=body.code.value,
            detail=body.detail,
            exc_type=type(exc).__name__,
        )
        code = body.code
        if code in {ErrorCode.CMS_AUTH}:
            status = 502
        elif code in {ErrorCode.LLM_RATE_LIMIT}:
            status = 429
        elif code in {ErrorCode.TIMEOUT, ErrorCode.LLM_TIMEOUT, ErrorCode.CMS_TIMEOUT}:
            status = 504
        elif code == ErrorCode.VALIDATION:
            status = 400
        return JSONResponse(status_code=status, content=error_dict(body))

    def _chat_response(
        *,
        thread_id: str,
        messages: list[Any],
        pending: list[PendingWriteView],
        phase: str | None,
    ) -> ChatResponse:
        runtime = rt()
        replies = messages_to_replies(messages)
        # Nếu chỉ có tool-call mid messages, vẫn đảm bảo assistant cuối nếu có text
        if not replies and messages:
            last = messages[-1]
            replies = [message_to_reply(last)]
        has_asst = any(r.role == "assistant" and (r.text or "").strip() for r in replies)
        if not has_asst:
            replies = [*replies, ChatReply(role="assistant", text=EMPTY_ANSWER_VI)]
        safe_replies: list[ChatReply] = []
        for r in replies:
            if r.role == "assistant":
                safe_replies.append(
                    ChatReply(role="assistant", text=_user_safe_assistant_text(r.text))
                )
            else:
                safe_replies.append(r)
        replies = safe_replies
        show_writes = bool(runtime.settings.enable_write_tools)
        return ChatResponse(
            thread_id=thread_id,
            messages=replies,
            interrupted=bool(pending) and show_writes,
            pending_writes=pending if show_writes else [],
            phase=phase,
            mode=runtime.chat_mode.value,
            enable_write_tools=show_writes,
        )

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/tools")
    async def list_tools() -> list[dict[str, Any]]:
        return rt().registry.as_openai_tools()

    @app.get("/api/mode", response_model=ModeInfo)
    async def current_mode() -> ModeInfo:
        runtime = rt()
        return ModeInfo(
            chat_mode=runtime.chat_mode.value,
            enable_write_tools=runtime.settings.enable_write_tools,
            tools=[t.name for t in runtime.registry.list_tools()],
            suggested_prompts=suggested_prompts_for_mode(runtime.chat_mode),
        )

    @app.get("/api/chat/history", response_model=HistoryResponse)
    async def chat_history(thread_id: str = Query(..., min_length=1)) -> HistoryResponse:
        runtime = rt()
        state = await runtime.aget_state(thread_id)
        values = getattr(state, "values", None) or {}
        messages = values.get("messages") or []
        return HistoryResponse(
            thread_id=thread_id,
            messages=messages_to_replies(list(messages)),
            mode=runtime.chat_mode.value,
        )

    @app.post("/api/chat", response_model=None)
    async def chat(
        body: ChatRequest, request: Request, response: Response
    ) -> ChatResponse | JSONResponse:
        request_id = new_request_id()
        try:
            user = await _require_chat_user(request, response)
            try:
                cid = body.resolved_conversation_id()
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            user_text = _compose_user_message(body)
            result = await rt().chat(
                user_text,
                thread_id=cid,
                auto_approve=body.auto_approve and rt().settings.enable_write_tools,
                actor=body.actor,
            )
            state = await rt().aget_state(cid)
            pending = _pending_from_state(state)
            out = _chat_response(
                thread_id=cid,
                messages=result.get("messages") or [],
                pending=pending,
                phase=result.get("phase"),
            )
            asst = ""
            for m in reversed(out.messages):
                if m.role == "assistant" and m.text.strip():
                    asst = m.text
                    break
            await _persist_turn(
                user=user, conversation_id=cid, user_text=user_text, assistant_text=asst
            )
            return out
        except HTTPException:
            raise
        except Exception as exc:
            return _json_error(exc, request_id=request_id)

    @app.post("/api/chat/stream")
    async def chat_stream(
        body: ChatRequest, request: Request, response: Response
    ) -> StreamingResponse:
        runtime_ = rt()
        request_id = new_request_id()
        user = await _require_chat_user(request, response)
        try:
            cid = body.resolved_conversation_id()
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        user_text = _compose_user_message(body)

        async def event_gen() -> AsyncIterator[str]:
            def sse(payload: dict[str, Any]) -> str:
                return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

            last_step = ""

            def step_event(message: str, **extra: Any) -> str | None:
                nonlocal last_step
                if not message or message == last_step:
                    return None
                last_step = message
                payload: dict[str, Any] = {"type": "step", "message": message, **extra}
                return sse(payload)

            first = step_event("Đang hiểu câu hỏi…", request_id=request_id)
            if first:
                yield first
            config = {"configurable": {"thread_id": cid}}
            try:
                agen = runtime_.graph.astream_events(
                    {
                        "messages": [HumanMessage(content=user_text)],
                        "auto_approve": body.auto_approve and runtime_.settings.enable_write_tools,
                        "thread_actor": body.actor,
                        "phase": "idle",
                    },
                    config=config,
                    version="v2",
                )
                saw_final_tokens = False
                model_starts = 0
                async with asyncio.timeout(runtime_.settings.chat_timeout_s):
                    async for event in agen:
                        kind = event.get("event")
                        if kind == "on_chat_model_start":
                            model_starts += 1
                            # Retry / second LLM turn: discard partial streamed text
                            if saw_final_tokens and model_starts > 1:
                                saw_final_tokens = False
                                yield sse({"type": "stream_reset"})
                            if model_starts > 1:
                                ev = step_event("Đang tổng hợp câu trả lời…")
                                if ev:
                                    yield ev
                        elif kind == "on_chat_model_stream":
                            chunk = event["data"]["chunk"]
                            text = sse_token_text(getattr(chunk, "content", "") or "")
                            if text:
                                saw_final_tokens = True
                                yield sse({"type": "token", "content": text})
                        elif kind == "on_tool_start":
                            name = str(event.get("name") or "tool")
                            ev = step_event(_step_for_tool(name, user_text), tool=name)
                            if ev:
                                yield ev
                            yield sse({"type": "tool_start", "name": name})
                        elif kind == "on_tool_end":
                            name = str(event.get("name") or "tool")
                            yield sse({"type": "tool_end", "name": name})

                state = await runtime_.aget_state(cid)
                # Final assistant text - luôn gửi trong done.text để UI thay thế markdown stream
                values = getattr(state, "values", None) or {}
                msgs = list(values.get("messages") or [])
                final_text = ""
                for msg in reversed(msgs):
                    reply = message_to_reply(msg)
                    if reply.role == "assistant" and (reply.text or "").strip():
                        final_text = reply.text
                        break
                if not final_text:
                    final_text = EMPTY_ANSWER_VI
                final_text = _user_safe_assistant_text(final_text)
                if not saw_final_tokens:
                    yield sse({"type": "message", "role": "assistant", "text": final_text})

                pending = _pending_from_state(state)
                if pending and runtime_.settings.enable_write_tools:
                    yield sse(
                        {
                            "type": "approval_required",
                            "pending_writes": [p.model_dump() for p in pending],
                        }
                    )
                try:
                    await _persist_turn(
                        user=user,
                        conversation_id=cid,
                        user_text=user_text,
                        assistant_text=final_text,
                    )
                except Exception as persist_exc:
                    log.warning(
                        "persist_turn_failed",
                        conversation_id=cid,
                        error=type(persist_exc).__name__,
                    )
                done_payload: dict[str, Any] = {
                    "type": "done",
                    "request_id": request_id,
                    "conversation_id": cid,
                    "text": final_text,
                }
                yield sse(done_payload)
            except TimeoutError:
                busy_msg = vi_message(ErrorCode.TIMEOUT)
                try:
                    await _persist_turn(
                        user=user,
                        conversation_id=cid,
                        user_text=user_text,
                        assistant_text=busy_msg,
                    )
                except Exception:
                    log.warning("persist_turn_failed", conversation_id=cid)
                yield sse({"type": "stream_reset"})
                yield sse({"type": "message", "role": "assistant", "text": busy_msg})
                body_err = error_dict(
                    error_body_from_exc(TimeoutError("CHAT_TIMEOUT"), request_id=request_id)
                )
                body_err["type"] = "error"
                body_err["message"] = busy_msg
                body_err.pop("detail", None)
                yield sse(body_err)
            except Exception as exc:
                code = classify_exception(exc)
                busy_msg = vi_message(code)
                try:
                    await _persist_turn(
                        user=user,
                        conversation_id=cid,
                        user_text=user_text,
                        assistant_text=busy_msg,
                    )
                except Exception:
                    log.warning("persist_turn_failed", conversation_id=cid)
                # One clean answer: clear partial stream, show friendly text once
                yield sse({"type": "stream_reset"})
                yield sse({"type": "message", "role": "assistant", "text": busy_msg})
                body_err = error_dict(error_body_from_exc(exc, request_id=request_id))
                body_err["type"] = "error"
                body_err["message"] = busy_msg
                body_err.pop("detail", None)
                log.error(
                    "stream_error",
                    request_id=request_id,
                    code=body_err.get("code"),
                    detail=sanitize_detail(str(exc)),
                )
                yield sse(body_err)

        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/resume", response_model=None)
    async def resume(body: ResumeRequest) -> ChatResponse | JSONResponse:
        request_id = new_request_id()
        try:
            if not rt().settings.enable_write_tools:
                return JSONResponse(
                    status_code=403,
                    content={
                        "success": False,
                        "code": "FORBIDDEN",
                        "message": "Chế độ chỉ đọc - không có thao tác ghi.",
                        "request_id": request_id,
                    },
                )
            decisions = [d.model_dump(exclude_none=True) for d in body.decisions]
            result = await rt().resume_approval(
                thread_id=body.thread_id,
                decisions=decisions,
                auto_approve=body.auto_approve,
            )
            state = await rt().aget_state(body.thread_id)
            pending = _pending_from_state(state)
            return _chat_response(
                thread_id=body.thread_id,
                messages=result.get("messages") or [],
                pending=pending,
                phase=result.get("phase"),
            )
        except Exception as exc:
            return _json_error(exc, request_id=request_id)

    @app.get("/api/audit/{thread_id}")
    async def audit(thread_id: str) -> list[dict[str, Any]]:
        return [e.to_replay_dict() for e in rt().audit.replay(thread_id)]

    @app.get("/admin/unanswered/report")
    async def unanswered_report(
        from_: str = Query(..., alias="from"),
        to: str = Query(...),
        authorization: str | None = Header(default=None),
        x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
    ) -> PlainTextResponse:
        expected = cfg.admin_token.get_secret_value() if cfg.admin_token else ""
        provided = x_admin_token or ""
        if authorization and authorization.lower().startswith("bearer "):
            provided = authorization[7:].strip()
        if not expected or provided != expected:
            raise HTTPException(401, "Unauthorized")
        store = rt().unanswered_store or UnansweredStore(cfg.unanswered_db)
        rows = store.list_between(from_, to)
        md = render_markdown_report(rows, from_iso=from_, to_iso=to)
        return PlainTextResponse(md, media_type="text/markdown; charset=utf-8")

    frontend_dir = Path(__file__).resolve().parents[3] / "frontend"
    if frontend_dir.exists():
        assets = frontend_dir / "assets"

        if assets.exists():

            class CachedStaticFiles(StaticFiles):
                def file_response(
                    self,
                    full_path: Any,
                    stat_result: Any,
                    scope: Any,
                    status_code: int = 200,
                ) -> Response:
                    resp = super().file_response(full_path, stat_result, scope, status_code)
                    resp.headers["Cache-Control"] = "public, max-age=86400, immutable"
                    return resp

            app.mount("/assets", CachedStaticFiles(directory=assets), name="assets")

        @app.get("/")
        async def index() -> HTMLResponse:
            index_path = frontend_dir / "index.html"
            if not index_path.exists():
                raise HTTPException(404, "UI chưa có")
            html = index_path.read_text(encoding="utf-8")
            html = re.sub(r"(\?v=)[^\"']+", rf"\g<1>{ASSET_VERSION}", html)
            return HTMLResponse(html, headers={"Cache-Control": "no-cache"})

    @app.get("/api/asset-version")
    async def asset_version() -> dict[str, str]:
        return {"version": ASSET_VERSION}

    return app
