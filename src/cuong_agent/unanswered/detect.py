"""Phát hiện deterministic câu hỏi chưa trả lời được."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class UnansweredReason(StrEnum):
    NO_SUITABLE_TOOL = "no_suitable_tool"
    TOOL_EMPTY_OR_NOT_FOUND = "tool_empty_or_not_found"
    TOOL_ERROR = "tool_error"
    MODEL_DECLINED = "model_declined"
    OUT_OF_SCOPE = "out_of_scope"


_EMPTY_MARKERS = (
    "not found",
    "không tìm thấy",
    "khong tim thay",
    "no data",
    "empty",
    "không có dữ liệu",
    "khong co du lieu",
    '"found": false',
    '"found":false',
)

_DECLINE_MARKERS = (
    "không thể trả lời",
    "khong the tra loi",
    "chưa hỗ trợ",
    "chua ho tro",
    "ngoài phạm vi",
    "ngoai pham vi",
    "i cannot answer",
    "i don't have access",
    "i do not have",
    "cannot help with that",
)


@dataclass(frozen=True)
class UnansweredSignal:
    reason: UnansweredReason
    tools_tried: list[str]


def _tool_payload_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        # Gemini / multimodal blocks — chỉ lấy text, không str(list)
        from cuong_agent.messages_text import normalize_message_content

        return normalize_message_content(content)
    if isinstance(content, dict):
        import json

        return json.dumps(content, ensure_ascii=False)
    return str(content)


def detect_unanswered(
    *,
    tool_results: list[tuple[str, Any]],
    final_text: str,
    had_tool_calls: bool,
) -> UnansweredSignal | None:
    """
    Trả về signal nếu vòng này không trả lời được từ tools.

    Ưu tiên: tool error > empty/not found > no tool + decline > model decline.
    """
    tools_tried = [name for name, _ in tool_results]
    errors = [
        name
        for name, content in tool_results
        if "error" in _tool_payload_text(content).lower()
        or "exception" in _tool_payload_text(content).lower()
        or "cms_http_" in _tool_payload_text(content).lower()
    ]
    if errors:
        return UnansweredSignal(UnansweredReason.TOOL_ERROR, tools_tried or errors)

    empties = [
        name
        for name, content in tool_results
        if any(m in _tool_payload_text(content).lower() for m in _EMPTY_MARKERS)
    ]
    if empties and had_tool_calls:
        # empty có thể là hợp lệ (xe không trong hàng) — chỉ coi unanswered
        # khi final text cũng thừa nhận không trả lời / ngoài phạm vi
        low = final_text.lower()
        if any(m in low for m in _DECLINE_MARKERS) or any(
            m in low for m in ("đã ghi nhận", "da ghi nhan", "noted")
        ):
            return UnansweredSignal(UnansweredReason.TOOL_EMPTY_OR_NOT_FOUND, tools_tried)

    low = final_text.lower()
    declined = any(m in low for m in _DECLINE_MARKERS)
    if not had_tool_calls and declined:
        return UnansweredSignal(UnansweredReason.NO_SUITABLE_TOOL, tools_tried)
    if declined:
        return UnansweredSignal(UnansweredReason.MODEL_DECLINED, tools_tried)
    return None


POLITE_VI_UNANSWERED = (
    "Xin lỗi, hiện tôi chưa trả lời được câu hỏi này từ dữ liệu CMS. "
    "Tôi đã ghi nhận câu hỏi để đội kỹ thuật bổ sung API/phạm vi hỗ trợ."
)
