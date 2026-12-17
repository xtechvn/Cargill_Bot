"""Graph nodes: LLM call và thực thi tool có cổng duyệt."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any
from uuid import uuid4

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from cuong_agent.cms.answer_guard import finalize_staff_answer
from cuong_agent.cms.stages import annotate_and_enrich_tool_content
from cuong_agent.config import default_system_prompt
from cuong_agent.dates import (
    DEFAULT_TZ,
    clock_context_block,
    format_resolved_for_prompt,
    resolve_relative_dates,
)
from cuong_agent.graph.state import AgentState, PendingToolCall
from cuong_agent.llm_gemini import (
    attach_thought_signatures,
    extract_thought_signatures,
    preserve_gemini_signatures_in_messages,
)
from cuong_agent.mcp.registry import ToolRegistry
from cuong_agent.messages_text import normalize_message_content
from cuong_agent.modes import ChatMode
from cuong_agent.observability.logging_setup import get_logger
from cuong_agent.permissions.gate import ApprovalGate, WriteWithoutApprovalError
from cuong_agent.permissions.models import (
    ApprovalEdit,
    ApprovalReject,
    parse_approval_decision,
)
from cuong_agent.persistence.audit import AuditEvent, AuditLogger
from cuong_agent.unanswered.detect import POLITE_VI_UNANSWERED, detect_unanswered
from cuong_agent.unanswered.mask import mask_pii
from cuong_agent.unanswered.store import UnansweredStore
from cuong_agent.unanswered.suggest import suggest_missing_api

log = get_logger("cuong_agent.graph.nodes")


def _tool_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {"_raw": raw}
    return {"_raw": raw}


def _thread_id_from_config(config: RunnableConfig | None) -> str:
    if not config:
        return "unknown"
    configurable = config.get("configurable") or {}
    thread_id = configurable.get("thread_id")
    return str(thread_id) if thread_id else "unknown"


def _last_user_text(messages: list[Any]) -> str:
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            return normalize_message_content(msg.content)
    return ""


def _collect_tool_results(messages: list[Any]) -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    for msg in messages:
        if isinstance(msg, ToolMessage):
            out.append((msg.name or "tool", msg.content))
    return out


def _trim_messages_for_llm(messages: list[Any], *, max_messages: int) -> list[Any]:
    """Giữ system + phần cuối lịch sử (giảm latency/cost)."""
    if max_messages <= 0 or len(messages) <= max_messages:
        return messages
    head: list[Any] = []
    rest = list(messages)
    if rest and isinstance(rest[0], SystemMessage):
        head = [rest[0]]
        rest = rest[1:]
    keep = max(1, max_messages - len(head))
    return [*head, *rest[-keep:]]


class GraphNodes:
    def __init__(
        self,
        model: BaseChatModel,
        registry: ToolRegistry,
        audit: AuditLogger,
        *,
        system_prompt: str | None = None,
        chat_mode: ChatMode = ChatMode.STAFF,
        unanswered_store: UnansweredStore | None = None,
        timezone: str = DEFAULT_TZ,
        history_max_messages: int = 20,
    ) -> None:
        self._model = model.bind_tools(registry.list_tools()) if registry.list_tools() else model
        self._registry = registry
        self._classifier = registry.classifier()
        self._audit = audit
        self._system_prompt = system_prompt or default_system_prompt()
        self._chat_mode = chat_mode
        self._unanswered = unanswered_store
        self._timezone = timezone
        self._history_max_messages = history_max_messages

    def _system_message_for_turn(self, messages: list[Any]) -> SystemMessage:
        user_text = _last_user_text(messages)
        parts = [self._system_prompt, clock_context_block(self._timezone)]
        resolved = resolve_relative_dates(user_text, tz_name=self._timezone)
        if resolved is not None:
            parts.append(format_resolved_for_prompt(resolved))
        parts.append(
            "Đếm/liệt kê đăng ký theo ngày: gọi count_registrations(date=YYYY-MM-DD, "
            "from_time?, to_time?). Dùng đúng headlineVi/summaryMarkdown/rows từ tool - "
            "không tự đếm. Cùng biển nhiều dòng = nhiều lượt. "
            "Audio gọi cân/máng: gọi get_vehicle_audio(plate hoặc vehicle_id); "
            "nếu user nói 'xe này' dùng biển từ lượt trước. "
            "Dùng summaryMarkdown từ tool - không bịa URL. "
            "Hỏi thông tin/bước theo biển: get_vehicle_by_plate. "
            "Theo 4 số cuối SĐT: gọi driver_vehicle_status(phoneLast4) "
            "(không tự chọn chuyến từ by-plate). Net thiếu → 'chưa có'."
        )
        return SystemMessage(content="\n\n".join(parts))

    async def _ainvoke_llm(self, messages: list[Any]) -> Any:
        """Gọi LLM; một lần retry khi Gemini/LLM 503 overloaded hoặc 429."""
        from cuong_agent.api.errors import ErrorCode, classify_exception

        try:
            return await self._model.ainvoke(messages)
        except Exception as first:
            if classify_exception(first) != ErrorCode.LLM_RATE_LIMIT:
                raise
            log.warning("llm_busy_retry", error=str(first)[:200])
            await asyncio.sleep(0.4)
            return await self._model.ainvoke(messages)

    async def call_model(self, state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        messages = list(state["messages"])
        sys = self._system_message_for_turn(messages)
        if messages and isinstance(messages[0], SystemMessage):
            messages = [sys, *messages[1:]]
        else:
            messages = [sys, *messages]
        messages = _trim_messages_for_llm(
            messages, max_messages=self._history_max_messages
        )
        # Gemini 3 (OpenAI-compat): echo thought_signature trên AIMessage có tool_calls
        messages = preserve_gemini_signatures_in_messages(messages)
        response = await self._ainvoke_llm(messages)
        if isinstance(response, AIMessage) and response.tool_calls:
            sigs = extract_thought_signatures(response)
            if sigs:
                response = attach_thought_signatures(response, sigs)

        user_text = _last_user_text(messages)
        # Force read tools khi model bỏ qua (count / audio)
        if isinstance(response, AIMessage) and not response.tool_calls:
            from cuong_agent.cms.answer_guard import is_count_list_intent
            from cuong_agent.cms.audio import is_audio_intent, resolve_plate_from_context

            names = {t.name for t in self._registry.list_tools()}
            prior_tools = _collect_tool_results(messages)
            draft = normalize_message_content(getattr(response, "content", "") or "")
            looks_finished_table = "|" in draft and len(draft) > 120

            if (
                is_audio_intent(user_text)
                and "get_vehicle_audio" in names
                and not any(n == "get_vehicle_audio" for n, _ in prior_tools)
            ):
                plate = resolve_plate_from_context(
                    user_text, messages=messages, tool_results=prior_tools
                )
                args_audio: dict[str, Any] = {}
                if plate:
                    args_audio["plate"] = plate
                resolved_a = resolve_relative_dates(user_text, tz_name=self._timezone)
                if resolved_a is not None:
                    args_audio["date"] = resolved_a.date_iso
                if args_audio.get("plate") or args_audio.get("vehicle_id"):
                    response = AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "get_vehicle_audio",
                                "args": args_audio,
                                "id": f"forced-{uuid4().hex[:12]}",
                                "type": "tool_call",
                            }
                        ],
                    )

            if (
                isinstance(response, AIMessage)
                and not response.tool_calls
            ):
                from cuong_agent.cms.audio import extract_plate_from_text
                from cuong_agent.cms.vehicle_answer import (
                    extract_phone_last4,
                    is_plate_info_intent,
                    is_step_intent,
                    resolved_plate_needing_detail,
                )

                want_vehicle = is_plate_info_intent(user_text) or is_step_intent(user_text)
                plate = extract_plate_from_text(user_text)
                last4 = extract_phone_last4(user_text)

                # Phone: một tool deterministic resolve+enrich (không để LLM chọn chuyến)
                if (
                    want_vehicle
                    and last4
                    and not plate
                    and "driver_vehicle_status" in names
                    and not any(
                        n in {"driver_vehicle_status", "get_my_vehicle"} for n, _ in prior_tools
                    )
                ):
                    response = AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "driver_vehicle_status",
                                "args": {"phoneLast4": last4},
                                "id": f"forced-{uuid4().hex[:12]}",
                                "type": "tool_call",
                            }
                        ],
                    )

                # Đã get_my_vehicle (phone) nhưng chưa by-plate → vẫn enrich đúng chuyến
                need_plate = resolved_plate_needing_detail(prior_tools)
                if (
                    isinstance(response, AIMessage)
                    and not response.tool_calls
                    and need_plate
                    and last4
                    and "get_vehicle_by_plate" in names
                    and not any(n == "get_vehicle_by_plate" for n, _ in prior_tools)
                ):
                    response = AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "get_vehicle_by_plate",
                                "args": {"plate": need_plate},
                                "id": f"forced-{uuid4().hex[:12]}",
                                "type": "tool_call",
                            }
                        ],
                    )

                if (
                    isinstance(response, AIMessage)
                    and not response.tool_calls
                    and want_vehicle
                    and not any(
                        n
                        in {
                            "get_vehicle_by_plate",
                            "get_vehicle",
                            "get_my_vehicle",
                            "driver_vehicle_status",
                        }
                        for n, _ in prior_tools
                    )
                ):
                    if plate and "get_vehicle_by_plate" in names:
                        response = AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "name": "get_vehicle_by_plate",
                                    "args": {"plate": plate},
                                    "id": f"forced-{uuid4().hex[:12]}",
                                    "type": "tool_call",
                                }
                            ],
                        )
                    elif last4 and "driver_vehicle_status" in names:
                        response = AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "name": "driver_vehicle_status",
                                    "args": {"phoneLast4": last4},
                                    "id": f"forced-{uuid4().hex[:12]}",
                                    "type": "tool_call",
                                }
                            ],
                        )
                    elif last4 and "get_my_vehicle" in names:
                        response = AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "name": "get_my_vehicle",
                                    "args": {"phoneLast4": last4},
                                    "id": f"forced-{uuid4().hex[:12]}",
                                    "type": "tool_call",
                                }
                            ],
                        )

            if (
                isinstance(response, AIMessage)
                and not response.tool_calls
                and self._chat_mode == ChatMode.STAFF
                and is_count_list_intent(user_text)
                and "count_registrations" in names
            ):
                already = any(n == "count_registrations" for n, _ in prior_tools)
                if not already and not prior_tools and not looks_finished_table:
                    resolved = resolve_relative_dates(user_text, tz_name=self._timezone)
                    args: dict[str, Any] = {}
                    if resolved is not None:
                        args["date"] = resolved.date_iso
                        if resolved.has_time_filter:
                            args["from_time"] = resolved.start.strftime("%H:%M")
                            args["to_time"] = resolved.end.strftime("%H:%M")
                    else:
                        from cuong_agent.dates import now_local

                        args["date"] = now_local(self._timezone).date().isoformat()
                    response = AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "count_registrations",
                                "args": args,
                                "id": f"forced-{uuid4().hex[:12]}",
                                "type": "tool_call",
                            }
                        ],
                    )

        # Final turn (không gọi tool) → guard số liệu + có thể ghi nhận unanswered
        if isinstance(response, AIMessage) and not response.tool_calls:
            thread_id = _thread_id_from_config(config)
            final_text = normalize_message_content(response.content)
            tool_results = _collect_tool_results(messages)
            had_tools = bool(tool_results)
            if self._chat_mode in {ChatMode.STAFF, ChatMode.DRIVER}:
                guarded = finalize_staff_answer(final_text, tool_results, user_text=user_text)
                if guarded != final_text:
                    response = AIMessage(content=guarded)
                    final_text = guarded
            signal = detect_unanswered(
                tool_results=tool_results,
                final_text=final_text,
                had_tool_calls=had_tools,
            )
            if signal is not None and self._unanswered is not None:
                question = _last_user_text(messages)
                masked = mask_pii(question)
                sug = suggest_missing_api(masked)
                self._unanswered.add(
                    mode=self._chat_mode.value,
                    thread_id=thread_id,
                    question_masked=masked,
                    reason=signal.reason.value,
                    tools_tried=signal.tools_tried,
                    suggested_api_name=sug.name,
                    suggested_api_params=sug.params,
                    suggested_data_needed=sug.data_needed,
                )
                # Trả lời lịch sự tiếng Việt
                response = AIMessage(content=POLITE_VI_UNANSWERED)

        return {"messages": [response], "phase": "thinking"}

    async def run_tools(self, state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        """
        Thực thi tool calls từ AIMessage cuối.

        Write tools → interrupt; chỉ chạy sau approval event.
        request_id = tool_call_id để ổn định khi LangGraph replay node lúc resume.
        """
        messages = state["messages"]
        last = messages[-1]
        if not isinstance(last, AIMessage) or not last.tool_calls:
            return {"phase": "done"}

        auto_approve = bool(state.get("auto_approve", False))
        gate = ApprovalGate(self._classifier, auto_approve=auto_approve)
        actor = state.get("thread_actor") or "user"
        thread_id = _thread_id_from_config(config)

        tool_messages: list[ToolMessage] = []
        pending_for_interrupt: list[PendingToolCall] = []

        executable: list[tuple[str, str, dict[str, Any], str | None]] = []

        for tc in last.tool_calls:
            name = tc["name"]
            args = _tool_args(tc.get("args"))
            call_id = tc.get("id") or str(uuid4())

            if gate.needs_interrupt(name):
                pending = gate.register_pending(name, args, request_id=call_id)
                pending_for_interrupt.append(
                    PendingToolCall(
                        request_id=pending.request_id,
                        tool_name=name,
                        arguments=args,
                        tool_call_id=call_id,
                    )
                )
                self._audit.append(
                    AuditEvent(
                        event_id=str(uuid4()),
                        thread_id=thread_id,
                        actor=actor,
                        tool_name=name,
                        arguments=args,
                        decision="pending",
                        request_id=pending.request_id,
                    )
                )
            else:
                audit_decision = "auto_approve_session" if auto_approve else "auto_read"
                self._audit.append(
                    AuditEvent(
                        event_id=str(uuid4()),
                        thread_id=thread_id,
                        actor=actor,
                        tool_name=name,
                        arguments=args,
                        decision=audit_decision,  # type: ignore[arg-type]
                    )
                )
                executable.append((call_id, name, args, None))

        user_text = _last_user_text(list(messages))
        for call_id, name, args, req_id in executable:
            tool_messages.append(
                await self._execute_one(
                    gate=gate,
                    thread_id=thread_id,
                    actor=actor,
                    call_id=call_id,
                    name=name,
                    args=args,
                    request_id=req_id,
                    user_text=user_text,
                )
            )
        executable.clear()

        if pending_for_interrupt:
            decision_payload = interrupt(
                {
                    "type": "approval_required",
                    "pending_writes": pending_for_interrupt,
                    "message": "Công cụ ghi cần được duyệt trước khi chạy.",
                }
            )
            decisions_raw = decision_payload
            if isinstance(decisions_raw, dict) and "decisions" in decisions_raw:
                decisions_list = decisions_raw["decisions"]
            elif isinstance(decisions_raw, list):
                decisions_list = decisions_raw
            elif isinstance(decisions_raw, dict):
                decisions_list = [decisions_raw]
            else:
                msg = f"Resume payload không hợp lệ: {decisions_raw!r}"
                raise ValueError(msg)

            by_id = {p["request_id"]: p for p in pending_for_interrupt}

            for raw in decisions_list:
                decision = parse_approval_decision(raw if isinstance(raw, dict) else dict(raw))
                pending_meta = by_id.get(decision.request_id)
                if pending_meta is None:
                    continue

                applied = gate.apply_decision(decision)
                if isinstance(decision, ApprovalReject):
                    self._audit.append(
                        AuditEvent(
                            event_id=str(uuid4()),
                            thread_id=thread_id,
                            actor=actor,
                            tool_name=pending_meta["tool_name"],
                            arguments=pending_meta["arguments"],
                            decision="rejected",
                            request_id=decision.request_id,
                            result={"reason": decision.reason},
                        )
                    )
                    tool_messages.append(
                        ToolMessage(
                            content=json.dumps(
                                {
                                    "status": "rejected",
                                    "reason": decision.reason or "Người dùng từ chối.",
                                },
                                ensure_ascii=False,
                            ),
                            tool_call_id=pending_meta["tool_call_id"],
                            name=pending_meta["tool_name"],
                        )
                    )
                    continue

                kind = "edited" if isinstance(decision, ApprovalEdit) else "approved"
                assert applied is not None
                self._audit.append(
                    AuditEvent(
                        event_id=str(uuid4()),
                        thread_id=thread_id,
                        actor=actor,
                        tool_name=pending_meta["tool_name"],
                        arguments=applied.arguments,
                        decision=kind,  # type: ignore[arg-type]
                        request_id=decision.request_id,
                    )
                )
                approved_args = gate.assert_may_execute(
                    pending_meta["tool_name"],
                    request_id=decision.request_id,
                )
                final_args = approved_args if approved_args is not None else applied.arguments
                executable.append(
                    (
                        pending_meta["tool_call_id"],
                        pending_meta["tool_name"],
                        final_args,
                        decision.request_id,
                    )
                )

        for call_id, name, args, req_id in executable:
            tool_messages.append(
                await self._execute_one(
                    gate=gate,
                    thread_id=thread_id,
                    actor=actor,
                    call_id=call_id,
                    name=name,
                    args=args,
                    request_id=req_id,
                    user_text=user_text,
                )
            )

        return {
            "messages": tool_messages,
            "pending_writes": [],
            "phase": "executing",
            "approval_decision": None,
        }

    async def _execute_one(
        self,
        *,
        gate: ApprovalGate,
        thread_id: str,
        actor: str,
        call_id: str,
        name: str,
        args: dict[str, Any],
        request_id: str | None,
        user_text: str = "",
    ) -> ToolMessage:
        if not gate._classifier.is_read_only(name) and not gate.auto_approve:
            if request_id is None:
                raise WriteWithoutApprovalError(
                    f"Invariant broken: write tool {name!r} without approval request_id"
                )
            assert request_id is not None

        started = time.perf_counter()
        try:
            tool = self._registry.get(name)
            from cuong_agent.cms.mcp_unwrap import tool_content_to_json_str

            result = await tool.ainvoke(args)
            content = tool_content_to_json_str(result)
            resolved = resolve_relative_dates(user_text, tz_name=self._timezone)
            content = annotate_and_enrich_tool_content(
                content, time_range=resolved, tz_name=self._timezone
            )
            latency_ms = (time.perf_counter() - started) * 1000.0
            self._audit.append(
                AuditEvent(
                    event_id=str(uuid4()),
                    thread_id=thread_id,
                    actor=actor,
                    tool_name=name,
                    arguments=args,
                    decision="executed",
                    result=content[:4000],
                    request_id=request_id,
                    latency_ms=round(latency_ms, 2),
                )
            )
            if request_id:
                gate.mark_executed(request_id)
            return ToolMessage(content=content, tool_call_id=call_id, name=name)
        except WriteWithoutApprovalError:
            raise
        except Exception as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            self._audit.append(
                AuditEvent(
                    event_id=str(uuid4()),
                    thread_id=thread_id,
                    actor=actor,
                    tool_name=name,
                    arguments=args,
                    decision="error",
                    error=str(exc),
                    request_id=request_id,
                    latency_ms=round(latency_ms, 2),
                )
            )
            return ToolMessage(
                content=json.dumps({"error": str(exc)}, ensure_ascii=False),
                tool_call_id=call_id,
                name=name,
            )


def route_after_model(state: AgentState) -> str:
    last = state["messages"][-1]
    if isinstance(last, AIMessage) and last.tool_calls:
        return "tools"
    return "__end__"
