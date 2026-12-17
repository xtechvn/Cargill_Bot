"""Mô hình phân biệt (discriminated union) cho quyết định duyệt."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class ToolAccessDecision(BaseModel):
    """Kết quả phân loại một tool call."""

    tool_name: str
    access: Literal["read_only", "requires_approval"]
    reason: str


class PendingWrite(BaseModel):
    """Tool ghi đang chờ duyệt — trạng thái interrupt."""

    request_id: str = Field(default_factory=lambda: str(uuid4()))
    tool_name: str
    arguments: dict[str, Any]
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Approve(BaseModel):
    kind: Literal["approve"] = "approve"
    request_id: str


class ApprovalReject(BaseModel):
    kind: Literal["reject"] = "reject"
    request_id: str
    reason: str | None = None


class ApprovalEdit(BaseModel):
    """Duyệt với đối số đã chỉnh sửa."""

    kind: Literal["edit"] = "edit"
    request_id: str
    arguments: dict[str, Any]


ApprovalDecision = Annotated[
    Approve | ApprovalReject | ApprovalEdit,
    Field(discriminator="kind"),
]


class ApprovalRequest(BaseModel):
    """Payload gửi UI khi interrupt."""

    pending: PendingWrite
    message: str = "Công cụ ghi cần được duyệt trước khi chạy."


def parse_approval_decision(data: dict[str, Any]) -> Approve | ApprovalReject | ApprovalEdit:
    """Parse quyết định từ resume payload — loại trừ trạng thái không hợp lệ."""
    kind = data.get("kind")
    if kind == "approve":
        return Approve.model_validate(data)
    if kind == "reject":
        return ApprovalReject.model_validate(data)
    if kind == "edit":
        return ApprovalEdit.model_validate(data)
    msg = f"Loại quyết định không hợp lệ: {kind!r}"
    raise ValueError(msg)
