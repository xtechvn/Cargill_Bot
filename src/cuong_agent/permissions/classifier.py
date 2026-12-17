"""Phân loại tool: read_only vs requires_approval (mặc định)."""

from __future__ import annotations

from cuong_agent.config import ToolAccessLevel
from cuong_agent.permissions.models import ToolAccessDecision


class PermissionClassifier:
    """
    Phân loại dựa trên cấu hình tường minh.

    Mọi tool không được đánh dấu read_only → requires_approval.
    """

    def __init__(self, tool_access: dict[str, ToolAccessLevel] | None = None) -> None:
        self._tool_access = dict(tool_access or {})

    def classify(self, tool_name: str) -> ToolAccessDecision:
        level = self._tool_access.get(tool_name, ToolAccessLevel.REQUIRES_APPROVAL)
        if level == ToolAccessLevel.READ_ONLY:
            return ToolAccessDecision(
                tool_name=tool_name,
                access="read_only",
                reason="Được đánh dấu read_only trong cấu hình.",
            )
        return ToolAccessDecision(
            tool_name=tool_name,
            access="requires_approval",
            reason=(
                "Không được đánh dấu read_only — mặc định requires_approval."
                if tool_name not in self._tool_access
                else "Được đánh dấu requires_approval trong cấu hình."
            ),
        )

    def is_read_only(self, tool_name: str) -> bool:
        return self.classify(tool_name).access == "read_only"

    def merge(self, extra: dict[str, ToolAccessLevel]) -> None:
        self._tool_access.update(extra)

    @property
    def mapping(self) -> dict[str, ToolAccessLevel]:
        return dict(self._tool_access)


def classify_tool(
    tool_name: str,
    tool_access: dict[str, ToolAccessLevel] | None = None,
) -> ToolAccessDecision:
    """Hàm tiện ích thuần — dễ kiểm thử property-based."""
    return PermissionClassifier(tool_access).classify(tool_name)
