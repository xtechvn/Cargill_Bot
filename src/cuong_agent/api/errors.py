"""Lỗi API có cấu trúc — không lộ secret, luôn có request_id."""

from __future__ import annotations

from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class ErrorCode(StrEnum):
    LLM_ERROR = "LLM_ERROR"
    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_RATE_LIMIT = "LLM_RATE_LIMIT"
    CMS_ERROR = "CMS_ERROR"
    CMS_TIMEOUT = "CMS_TIMEOUT"
    CMS_AUTH = "CMS_AUTH"
    MCP_ERROR = "MCP_ERROR"
    TIMEOUT = "TIMEOUT"
    INTERNAL = "INTERNAL"
    VALIDATION = "VALIDATION"


# Cùng một câu thân thiện cho 429 và Gemini 503 overloaded (không lộ HTTP).
LLM_BUSY_VI = "Mô hình AI đang bận hoặc giới hạn tốc độ, vui lòng thử lại sau."

_VI_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.LLM_ERROR: "Mô hình AI đang lỗi/quá tải, vui lòng thử lại.",
    ErrorCode.LLM_TIMEOUT: "Mô hình AI phản hồi quá chậm, vui lòng thử lại.",
    ErrorCode.LLM_RATE_LIMIT: LLM_BUSY_VI,
    ErrorCode.CMS_ERROR: "Không lấy được dữ liệu từ CMS, vui lòng thử lại.",
    ErrorCode.CMS_TIMEOUT: "CMS phản hồi quá chậm, vui lòng thử lại.",
    ErrorCode.CMS_AUTH: "CMS từ chối API key (401/403). Kiểm tra CMS_API_READ_KEY / DRIVER_KEY.",
    ErrorCode.MCP_ERROR: "Lỗi kết nối tool MCP, vui lòng thử lại.",
    ErrorCode.TIMEOUT: "Yêu cầu quá thời gian chờ, vui lòng thử lại.",
    ErrorCode.INTERNAL: "Lỗi hệ thống chatbot, vui lòng thử lại.",
    ErrorCode.VALIDATION: "Yêu cầu không hợp lệ.",
}


class ApiErrorBody(BaseModel):
    success: bool = False
    code: ErrorCode
    message: str
    request_id: str = Field(default_factory=lambda: str(uuid4()))
    detail: str | None = None  # kỹ thuật, đã sanitize


def new_request_id() -> str:
    return str(uuid4())


def vi_message(code: ErrorCode) -> str:
    return _VI_MESSAGES.get(code, _VI_MESSAGES[ErrorCode.INTERNAL])


def sanitize_detail(text: str, *, max_len: int = 400) -> str:
    """Che API key / token trong chuỗi lỗi."""
    import re

    out = text
    out = re.sub(r"(?i)(api[_-]?key|token|authorization)\s*[:=]\s*\S+", r"\1=[REDACTED]", out)
    out = re.sub(r"\bAIza[0-9A-Za-z\-_]{10,}\b", "[REDACTED]", out)
    out = re.sub(r"\bsk-[0-9A-Za-z]{10,}\b", "[REDACTED]", out)
    out = re.sub(r"\bgsk_[0-9A-Za-z]{10,}\b", "[REDACTED]", out)
    return out[:max_len]


def classify_exception(exc: BaseException) -> ErrorCode:
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    if "timeout" in name or "timeout" in text or "timed out" in text:
        if "cms" in text:
            return ErrorCode.CMS_TIMEOUT
        return (
            ErrorCode.LLM_TIMEOUT
            if "llm" in text or "openai" in text or "gemini" in text
            else ErrorCode.TIMEOUT
        )
    if "429" in text or "rate limit" in text or "resource_exhausted" in text:
        return ErrorCode.LLM_RATE_LIMIT
    # Gemini 503 overloaded / UNAVAILABLE → cùng thông báo bận như 429
    llmish = (
        "gemini" in text
        or "google" in text
        or "generative" in text
        or "llm" in text
        or "openai" in name
        or "gemini" in name
        or "google" in name
        or "anthropic" in name
    )
    if "overloaded" in text or "high demand" in text:
        return ErrorCode.LLM_RATE_LIMIT
    if llmish and ("503" in text or "unavailable" in text):
        return ErrorCode.LLM_RATE_LIMIT
    if "401" in text or "403" in text or "unauthorized" in text or "forbidden" in text:
        return ErrorCode.CMS_AUTH
    if "cms" in text or "httpx" in name:
        return ErrorCode.CMS_ERROR
    if "mcp" in text:
        return ErrorCode.MCP_ERROR
    if "invalid_argument" in text or "thought_signature" in text or "400" in text:
        return ErrorCode.LLM_ERROR
    if "openai" in name or "gemini" in name or "anthropic" in name or "google" in name:
        return ErrorCode.LLM_ERROR
    return ErrorCode.INTERNAL


def error_body_from_exc(exc: BaseException, *, request_id: str | None = None) -> ApiErrorBody:
    code = classify_exception(exc)
    return ApiErrorBody(
        code=code,
        message=vi_message(code),
        request_id=request_id or new_request_id(),
        detail=sanitize_detail(f"{type(exc).__name__}: {exc}"),
    )


def error_dict(body: ApiErrorBody) -> dict[str, Any]:
    return body.model_dump(mode="json")
