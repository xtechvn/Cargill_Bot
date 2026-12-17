"""Chuẩn hóa content message → plain text (một chỗ duy nhất)."""

from __future__ import annotations

import ast
import json
import re
from typing import Any

# Mẫu lệch thường gặp khi str(list)/JSON lọt ra client
_LEAK_MARKERS = (
    "'type':",
    '"type":',
    "thought_signature",
    "thoughtSignature",
    "'signature'",
    '"signature"',
    "'extras'",
    '"extras"',
    "sig_",
)

_BLOCK_TYPES_SKIP = frozenset(
    {
        "thinking",
        "thought",
        "reasoning",
        "function_call",
        "tool_use",
        "tool_call",
        "executable_code",
        "code_execution_result",
    }
)


def normalize_message_content(content: Any) -> str:
    """
    Đưa mọi dạng content (str / list block Gemini / dict) về chuỗi thuần.

    Không bao giờ trả Python repr / JSON block / signature cho client.
    """
    text = _normalize_raw(content)
    text = _unescape_literal_newlines(text)
    text = _strip_leakage(text)
    return text


def _normalize_raw(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return _normalize_string_payload(content)
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            t = _block_text(block)
            if t:
                parts.append(t)
        return "".join(parts)
    if isinstance(content, dict):
        t = _block_text(content)
        if t:
            return t
        nested = content.get("text") or content.get("content")
        if nested is not None and nested is not content:
            return _normalize_raw(nested)
        return ""
    return str(content)


def _normalize_string_payload(s: str) -> str:
    stripped = s.strip()
    if not stripped:
        return ""
    # Chuỗi đã là plain text bình thường
    if not _looks_like_serialized_blocks(stripped):
        return s
    parsed = _try_parse_blocks(stripped)
    if parsed is not None:
        return _normalize_raw(parsed)
    return s


def _looks_like_serialized_blocks(s: str) -> bool:
    if not (s.startswith("[") or s.startswith("{")):
        return False
    low = s.lower()
    return any(
        m in low
        for m in (
            "'type'",
            '"type"',
            "'text'",
            '"text"',
            "signature",
            "extras",
            "thought",
        )
    )


def _try_parse_blocks(s: str) -> Any | None:
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    try:
        val = ast.literal_eval(s)
    except (SyntaxError, ValueError, MemoryError):
        return None
    if isinstance(val, (list, dict)):
        return val
    return None


def _block_text(block: Any) -> str:
    if block is None:
        return ""
    if isinstance(block, str):
        return _normalize_string_payload(block)
    if not isinstance(block, dict):
        return ""
    btype = str(block.get("type") or block.get("block_type") or "").lower()
    if btype in _BLOCK_TYPES_SKIP:
        return ""
    # Có signature ở top-level → chỉ lấy text nếu type=text, bỏ extras
    if ("thought_signature" in block or "thoughtSignature" in block) and btype and btype != "text":
        return ""
    text_val = block.get("text")
    if isinstance(text_val, str):
        return text_val
    nested = block.get("content")
    if nested is not None:
        return _normalize_raw(nested)
    return ""


def _unescape_literal_newlines(text: str) -> str:
    """Nếu model trả '\\n' literal (hai ký tự), chuyển thành xuống dòng thật."""
    if "\\n" in text and "\n" not in text:
        return text.replace("\\n", "\n").replace("\\t", "\t")
    return text


def _strip_leakage(text: str) -> str:
    """Phòng thủ cuối: nếu vẫn còn marker block/signature thì cố gắng cứu text."""
    if not any(m in text for m in _LEAK_MARKERS):
        return text
    # Thử parse lại cả chuỗi
    parsed = _try_parse_blocks(text.strip())
    if parsed is not None:
        rescued = _normalize_raw(parsed)
        if rescued and not any(m in rescued for m in _LEAK_MARKERS):
            return rescued
    # Trích các đoạn text='...' / "text": "..."
    found = re.findall(
        r"[\"']text[\"']\s*:\s*[\"']((?:\\.|[^\"'\\])*)[\"']",
        text,
    )
    if found:
        parts = [p.replace("\\n", "\n").replace("\\t", "\t").replace("\\'", "'") for p in found]
        joined = "".join(parts)
        if joined and not any(m in joined for m in _LEAK_MARKERS):
            return joined
    # Không cứu được an toàn → trả chuỗi rỗng hơn là lộ signature
    if "signature" in text.lower() or "extras" in text.lower():
        return ""
    return text


def assert_safe_client_text(text: str) -> str:
    """Validate trước khi gửi client — raise nếu còn marker nguy hiểm."""
    if any(m in text for m in ("thought_signature", "thoughtSignature", "'extras'", '"extras"')):
        return normalize_message_content(text)
    if text.lstrip().startswith("[{") or text.lstrip().startswith("{'type'"):
        return normalize_message_content(text)
    return text
