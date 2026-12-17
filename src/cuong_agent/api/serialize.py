"""Serialize LangChain messages → ChatReply (plain text only)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from cuong_agent.api.schemas import ChatReply
from cuong_agent.messages_text import assert_safe_client_text, normalize_message_content
from cuong_agent.modes import ChatMode


def suggested_prompts_for_mode(mode: ChatMode) -> list[str]:
    if mode == ChatMode.DRIVER:
        return [
            "Xe của tôi đang ở bước nào?",
            "Tôi đã được gọi cân chưa?",
            "Đăng kiểm xe tôi còn hạn không?",
            "Quy tắc đăng ký online là gì?",
        ]
    return [
        "Tra cứu biển số xe",
        "Xe đang chờ ở máng nào?",
        "Thống kê hôm nay",
        "Đăng kiểm sắp hết hạn",
        "Ngoại lệ cân hôm nay",
        "Đếm xe theo từng bước",
    ]


def message_to_reply(msg: BaseMessage, *, timestamp: str | None = None) -> ChatReply:
    role: str = "unknown"
    name: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None

    if isinstance(msg, HumanMessage):
        role = "user"
    elif isinstance(msg, AIMessage):
        role = "assistant"
        if msg.tool_calls:
            tool_calls = [
                {"name": tc["name"], "args": tc.get("args", {}), "id": tc.get("id")}
                for tc in msg.tool_calls
            ]
    elif isinstance(msg, ToolMessage):
        role = "tool"
        name = msg.name
        tool_call_id = msg.tool_call_id
    elif isinstance(msg, SystemMessage):
        role = "system"

    text = assert_safe_client_text(normalize_message_content(msg.content))
    return ChatReply(
        role=role,  # type: ignore[arg-type]
        text=text,
        name=name,
        tool_calls=tool_calls,
        tool_call_id=tool_call_id,
        timestamp=timestamp or datetime.now(UTC).isoformat(),
    )


def messages_to_replies(messages: list[BaseMessage] | list[Any]) -> list[ChatReply]:
    out: list[ChatReply] = []
    for msg in messages:
        if isinstance(msg, SystemMessage):
            continue
        # Ẩn tool noise khỏi UI lịch sử (tuỳ chọn: chỉ user/assistant)
        if isinstance(msg, ToolMessage):
            continue
        if (
            isinstance(msg, AIMessage)
            and msg.tool_calls
            and not normalize_message_content(msg.content)
        ):
            # AI chỉ gọi tool, chưa có câu trả lời — bỏ qua trong history UI
            continue
        out.append(message_to_reply(msg))
    return out


def sse_token_text(raw: Any) -> str:
    """Token stream → plain text an toàn."""
    return assert_safe_client_text(normalize_message_content(raw))
