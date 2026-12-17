"""Pydantic schemas cho API — không import MCP client."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from cuong_agent.messages_text import assert_safe_client_text, normalize_message_content


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    thread_id: str | None = Field(default=None, min_length=1)
    # Alias of thread_id — topics UI prefers conversation_id
    conversation_id: str | None = Field(default=None, min_length=1)
    auto_approve: bool = False
    actor: str = "user"
    # Driver form optional fields
    plate: str | None = None
    phone_last4: str | None = Field(default=None, alias="phoneLast4")

    model_config = {"populate_by_name": True}

    def resolved_conversation_id(self) -> str:
        cid = (self.conversation_id or self.thread_id or "").strip()
        if not cid:
            raise ValueError("conversation_id hoặc thread_id bắt buộc")
        return cid


class ApprovalDecisionIn(BaseModel):
    kind: Literal["approve", "reject", "edit"]
    request_id: str
    reason: str | None = None
    arguments: dict[str, Any] | None = None


class ResumeRequest(BaseModel):
    thread_id: str
    decisions: list[ApprovalDecisionIn]
    auto_approve: bool = False


class AutoApproveRequest(BaseModel):
    thread_id: str
    enabled: bool


class ToolCallView(BaseModel):
    name: str
    arguments: dict[str, Any]
    request_id: str | None = None


class PendingWriteView(BaseModel):
    request_id: str
    tool_name: str
    arguments: dict[str, Any]
    tool_call_id: str


class ChatReply(BaseModel):
    """Một tin nhắn đã chuẩn hóa — `text` luôn plain string, không block/signature."""

    role: Literal["user", "assistant", "tool", "system", "unknown"] = "assistant"
    text: str = ""
    name: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None
    timestamp: str | None = None

    @field_validator("text", mode="before")
    @classmethod
    def _coerce_text(cls, v: Any) -> str:
        return assert_safe_client_text(normalize_message_content(v))


class ChatResponse(BaseModel):
    thread_id: str
    messages: list[ChatReply]
    interrupted: bool = False
    pending_writes: list[PendingWriteView] = Field(default_factory=list)
    phase: str | None = None
    mode: str | None = None
    enable_write_tools: bool = False


class HistoryResponse(BaseModel):
    thread_id: str
    messages: list[ChatReply]
    mode: str | None = None


class ModeInfo(BaseModel):
    chat_mode: str
    enable_write_tools: bool
    tools: list[str]
    suggested_prompts: list[str]
