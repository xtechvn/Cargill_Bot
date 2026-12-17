"""
Cổng duyệt: bất biến — tool ghi không bao giờ chạy khi thiếu sự kiện duyệt.

Tiền/hậu điều kiện được enforce bằng assertion và exception tường minh.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from cuong_agent.permissions.classifier import PermissionClassifier
from cuong_agent.permissions.models import (
    ApprovalDecision,
    ApprovalEdit,
    ApprovalReject,
    Approve,
    PendingWrite,
)


class WriteWithoutApprovalError(RuntimeError):
    """Vi phạm bất biến: cố chạy tool ghi khi chưa có duyệt."""


class ApprovalGate:
    """
    Theo dõi pending writes và chỉ cho phép thực thi sau approve/edit.

    auto_approve=True chỉ khi người dùng chủ động bật trong session.
    """

    def __init__(
        self,
        classifier: PermissionClassifier,
        *,
        auto_approve: bool = False,
    ) -> None:
        self._classifier = classifier
        self._auto_approve = auto_approve
        self._pending: dict[str, PendingWrite] = {}
        self._approved_ids: set[str] = set()
        # request_id -> args đã duyệt (có thể đã edit)
        self._approved_args: dict[str, dict[str, Any]] = {}

    @property
    def auto_approve(self) -> bool:
        return self._auto_approve

    def set_auto_approve(self, enabled: bool) -> None:
        """Chỉ bật khi người dùng cố ý — không mặc định."""
        self._auto_approve = enabled

    def needs_interrupt(self, tool_name: str) -> bool:
        if self._auto_approve:
            return False
        return not self._classifier.is_read_only(tool_name)

    def register_pending(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        request_id: str | None = None,
    ) -> PendingWrite:
        """Đăng ký write đang chờ — precondition: tool cần duyệt.

        request_id ổn định (vd. tool_call_id) để LangGraph resume khớp sau khi node replay.
        """
        assert self.needs_interrupt(tool_name), (
            "register_pending chỉ dành cho tool requires_approval khi auto_approve=False"
        )
        pending = PendingWrite(
            request_id=request_id or str(uuid4()),
            tool_name=tool_name,
            arguments=dict(arguments),
        )
        self._pending[pending.request_id] = pending
        return pending

    def apply_decision(self, decision: ApprovalDecision) -> PendingWrite | None:
        """
        Áp dụng quyết định người dùng.

        Returns pending đã xử lý, hoặc None nếu reject.
        """
        request_id = decision.request_id
        pending = self._pending.get(request_id)
        if pending is None:
            msg = f"Không tìm thấy yêu cầu duyệt: {request_id}"
            raise KeyError(msg)

        if isinstance(decision, ApprovalReject):
            del self._pending[request_id]
            return None

        if isinstance(decision, Approve):
            self._approved_ids.add(request_id)
            self._approved_args[request_id] = dict(pending.arguments)
            del self._pending[request_id]
            return pending

        # Remaining branch: ApprovalEdit (mypy narrows union)
        edited: ApprovalEdit = decision
        self._approved_ids.add(request_id)
        self._approved_args[request_id] = dict(edited.arguments)
        updated = pending.model_copy(update={"arguments": dict(edited.arguments)})
        del self._pending[request_id]
        return updated

    def assert_may_execute(
        self,
        tool_name: str,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any] | None:
        """
        Precondition trước khi gọi tool.

        - read_only / auto_approve: cho phép, trả None (dùng args gốc)
        - requires_approval: bắt buộc request_id đã approve; trả args đã duyệt

        Postcondition: nếu hàm trả về không lỗi thì việc thực thi được phép.
        """
        if self._classifier.is_read_only(tool_name) or self._auto_approve:
            return None

        if request_id is None or request_id not in self._approved_ids:
            raise WriteWithoutApprovalError(
                f"Tool ghi {tool_name!r} không được chạy khi thiếu sự kiện duyệt "
                f"(request_id={request_id!r})."
            )

        args = self._approved_args.get(request_id)
        assert args is not None, "approved_ids và approved_args phải đồng bộ"
        # Tiêu thụ one-shot để tránh tái sử dụng duyệt cũ
        self._approved_ids.discard(request_id)
        consumed = self._approved_args.pop(request_id)
        return consumed

    def mark_executed(self, request_id: str) -> None:
        """Postcondition hook — đảm bảo không còn pending/approved sót."""
        assert request_id not in self._pending
        assert request_id not in self._approved_ids

    @property
    def pending_writes(self) -> list[PendingWrite]:
        return list(self._pending.values())
