"""Typed agent state — loại trừ trạng thái mơ hồ."""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, NotRequired, TypedDict

from langchain_core.messages import BaseMessage


class PendingToolCall(TypedDict):
    request_id: str
    tool_name: str
    arguments: dict[str, Any]
    tool_call_id: str


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], operator.add]
    auto_approve: bool
    # Khi interrupt: danh sách write đang chờ
    pending_writes: NotRequired[list[PendingToolCall]]
    # Sau resume: quyết định người dùng (discriminated)
    approval_decision: NotRequired[dict[str, Any] | None]
    # Phase giúp UI / debug
    phase: NotRequired[Literal["idle", "thinking", "awaiting_approval", "executing", "done"]]
    thread_actor: NotRequired[str]
